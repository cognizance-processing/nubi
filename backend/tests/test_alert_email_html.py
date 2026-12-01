"""Alert emails: multipart plain + branded HTML, plain fallback, real sender wiring."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from app.email.templates import (
    LOGO_CID,
    alert_headline,
    format_alert_email_plain,
    inline_images,
    render_alert_email,
)
from app.jobs.report import NullSender, SmtpEmailSender
from app.notify.alerts import format_alert_text, notify_alert
from app.notify.channels import EmailChannel


def _event(**over: Any) -> dict[str, Any]:
    e = {
        "kind": "flow_run",
        "status": "failed",
        "name": "Nightly load",
        "id": "run-42",
        "error": "connection refused",
    }
    e.update(over)
    return e


def _send(event: dict[str, Any], image_png: bytes | None = None) -> dict[str, Any]:
    sender = NullSender()
    EmailChannel(sender, recipient="ops@example.com").send_alert(
        event, format_alert_text(event), image_png
    )
    return sender.sent[0]


# ── alert_headline / render_alert_email ────────────────────────────────────


@pytest.mark.parametrize(
    ("kind", "status", "expected"),
    [
        ("flow_run", "failed", "Flow run failed"),
        ("task_run", "timed_out", "Task run timed out"),
        ("job_run", "error", "Job run errored"),
        ("flow_run", "cancelled", "Flow run was cancelled"),
        (None, None, "Run needs attention"),
    ],
)
def test_alert_headline(kind, status, expected):
    assert alert_headline(kind, status) == expected


def test_render_has_heading_logo_fields_and_error():
    html = render_alert_email(
        kind="flow_run", status="failed", name="Nightly load", run_id="run-42",
        org_id="org-1", error="boom\nline2",
    )
    assert "Flow run failed</h1>" in html
    assert f'src="cid:{LOGO_CID}"' in html
    for value in ("Nightly load", "run-42", "org-1"):
        assert value in html
    assert "boom<br>line2" in html
    assert "Open flows" not in html


def test_render_escapes_every_event_field():
    html = render_alert_email(
        kind="<k>", status="<s>", name="<script>x</script>", run_id='"id"&',
        org_id="<o>", error="<img src=x onerror=1>", cta_url="https://a.example/flows?a=1&b=2",
    )
    for raw in ("<script>", "<k>", "<s>", "<o>", "<img src=x"):
        assert raw not in html
    assert "&lt;script&gt;x&lt;/script&gt;" in html
    assert "&quot;id&quot;&amp;" in html
    assert 'href="https://a.example/flows?a=1&amp;b=2"' in html


def test_render_has_no_chat_markup():
    html = render_alert_email(kind="flow_run", status="failed", name="N")
    assert ":red_circle:" not in html and "*Name:*" not in html


def test_render_caps_error_at_500_chars():
    html = render_alert_email(kind="flow_run", status="failed", name="N", error="E" * 900)
    assert "E" * 500 in html and "E" * 501 not in html


# ── EmailChannel.send_alert ────────────────────────────────────────────────


# conftest sets FRONTEND_URL=http://localhost:3000
_CTA = "http://localhost:3000/flows"


def test_format_alert_email_plain():
    plain = format_alert_email_plain(_event(org_id="org-1"), cta_url=_CTA)
    assert plain.split("\n") == [
        "Flow run failed: Nightly load",
        "",
        "Name: Nightly load",
        "Status: failed",
        "Run ID: run-42",
        "Org: org-1",
        "",
        "Error:",
        "connection refused",
        "",
        f"Open flows: {_CTA}",
    ]


def test_format_alert_email_plain_minimal_and_capped():
    plain = format_alert_email_plain({"kind": "job_run", "status": "error", "name": "J", "error": "E" * 900})
    assert plain.splitlines()[0] == "Job run errored: J"
    assert "Run ID" not in plain and "Org:" not in plain and "Open flows" not in plain
    assert "E" * 500 in plain and "E" * 501 not in plain


def test_send_alert_records_html_plain_and_logo():
    event = _event()
    sent = _send(event)
    plain = format_alert_email_plain(event, cta_url=_CTA)
    assert sent["to"] == "ops@example.com"
    assert sent["subject"] == "[Nubi Alert] Flow run failed: Nightly load"
    assert sent["body"] == plain
    assert sent["attachment_name"] == "alert.txt"
    assert sent["attachment_data"] == plain.encode("utf-8")
    for markup in (":red_circle:", "*", "—"):
        assert markup not in sent["subject"] and markup not in sent["body"]
    assert sent["inline_images"] == inline_images()
    assert "Flow run failed</h1>" in sent["html"]


def test_send_alert_keeps_chart_attachment():
    sent = _send(_event(), image_png=b"\x89PNG fake")
    assert sent["attachment_name"] == "chart.png"
    assert sent["attachment_data"] == b"\x89PNG fake"
    assert sent["html"]


def test_send_alert_cta_from_frontend_url():
    # conftest sets FRONTEND_URL=http://localhost:3000
    assert 'href="http://localhost:3000/flows"' in _send(_event())["html"]


def test_send_alert_no_cta_without_frontend_url():
    with patch("app.config.get_settings", return_value=SimpleNamespace(FRONTEND_URL="")):
        sent = _send(_event())
    assert sent["html"] and "Open flows" not in sent["html"]


def test_send_alert_without_recipient_is_noop():
    sender = NullSender()
    EmailChannel(sender).send_alert(_event(), "text")
    assert sender.sent == []


@pytest.mark.parametrize("target", ["render_alert_email", "inline_images"])
def test_html_failure_falls_back_to_plain(target, caplog):
    event = _event()
    with patch(f"app.email.templates.{target}", side_effect=OSError("logo missing")):
        sent = _send(event)
    assert sent["html"] is None
    assert sent["inline_images"] is None
    assert sent["body"] == format_alert_email_plain(event, cta_url=_CTA)
    assert sent["attachment_name"] == "alert.txt"
    assert "HTML render failed" in caplog.text
    assert "kind=flow_run id=run-42 status=failed" in caplog.text


def test_plain_failure_falls_back_to_alert_text(caplog):
    event = _event()
    with patch("app.email.templates.format_alert_email_plain", side_effect=ValueError("bad")):
        sent = _send(event)
    assert sent["body"] == format_alert_text(event)
    assert sent["attachment_data"] == format_alert_text(event).encode("utf-8")
    assert sent["html"]
    assert "plain text failed" in caplog.text
    assert "kind=flow_run id=run-42 status=failed" in caplog.text


# ── notify_alert dispatch ──────────────────────────────────────────────────


def test_notify_alert_uses_send_alert_for_email_and_send_for_others():
    sender = NullSender()
    email = EmailChannel(sender, recipient="ops@example.com")

    class PlainOnly:
        def __init__(self):
            self.sent = []

        def send(self, text, image_png=None):
            self.sent.append(text)

    plain = PlainOnly()
    notify_alert(_event(), channels=[email, plain])
    assert sender.sent[0]["html"]
    assert plain.sent == [format_alert_text(_event())]


def test_configured_alert_channel_uses_alert_purpose_sender():
    smtp = SmtpEmailSender(host="localhost", port=1025, use_tls=False, from_addr="a@example.com")
    settings = SimpleNamespace(ALERT_EMAIL_RECIPIENT="ops@example.com")
    with patch("app.config.get_settings", return_value=settings), patch(
        "app.jobs.report.get_default_sender", return_value=smtp
    ) as gds:
        from app.notify.alerts import _get_configured_channels

        channels = _get_configured_channels()
    gds.assert_called_once_with(purpose="alert")
    assert len(channels) == 1 and channels[0].sender is smtp


def test_org_integrations_get_alert_sender():
    smtp = object()
    settings = SimpleNamespace(ALERT_EMAIL_RECIPIENT="")
    with patch("app.config.get_settings", return_value=settings), patch(
        "app.jobs.report.get_default_sender", return_value=smtp
    ), patch("app.notify.alerts._org_integration_channels", return_value=[]) as org:
        from app.notify.alerts import _get_configured_channels

        _get_configured_channels("org-1")
    org.assert_called_once_with("org-1", smtp)


# ── SMTP: alternative(plain, related(html, logo)) + attachment ─────────────


def test_smtp_alert_is_mixed_alternative_related_plus_attachment():
    captured: dict[str, Any] = {}

    class _FakeSMTP:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, **kw):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg):
            captured["msg"] = msg

    sender = SmtpEmailSender(host="localhost", port=1025, use_tls=False, from_addr="no-reply@example.com")
    event = _event()
    with patch("app.jobs.report.smtplib.SMTP", _FakeSMTP):
        EmailChannel(sender, recipient="ops@example.com").send_alert(event, format_alert_text(event))
    msg = captured["msg"]

    assert msg.get_content_type() == "multipart/mixed"
    assert msg["Subject"] == "[Nubi Alert] Flow run failed: Nightly load"
    alternative, attachment = list(msg.iter_parts())
    plain, related = list(alternative.iter_parts())
    assert plain.get_content_type() == "text/plain"
    assert plain.get_content().rstrip("\n") == format_alert_email_plain(event, cta_url=_CTA)
    html_part, logo = list(related.iter_parts())
    assert html_part.get_content_type() == "text/html"
    assert logo["Content-ID"] == f"<{LOGO_CID}>"
    assert logo.get_content_disposition() == "inline"
    assert attachment.get_filename() == "alert.txt"
    assert attachment.get_content_disposition() == "attachment"
