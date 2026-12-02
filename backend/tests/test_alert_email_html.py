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


# ── subject: event fields are collapsed to one header line ─────────────────


def _smtp_capture(send) -> Any:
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
    with patch("app.jobs.report.smtplib.SMTP", _FakeSMTP):
        send(EmailChannel(sender, recipient="ops@example.com"))
    return captured.get("msg")


@pytest.mark.parametrize("field", ["name", "kind", "status"])
def test_newline_in_event_field_still_delivers_one_line_subject(field):
    event = _event(**{field: {"name": "My\r\nFlow\n", "kind": "flow\nrun", "status": "timed\r\nout"}[field]})
    msg = _smtp_capture(lambda ch: notify_alert(event, channels=[ch]))
    assert msg is not None, "alert was dropped"
    subject = str(msg["Subject"])
    assert "\n" not in subject and "\r" not in subject
    assert subject.startswith("[Nubi Alert] ")


def test_newline_in_name_subject_text():
    sent = _send(_event(name="My\nFlow"))
    assert sent["subject"] == "[Nubi Alert] Flow run failed: My Flow"


# ── chat.notify.notify_flow_run: the real flow-failure path ────────────────


def _flow_run_event(**over: Any) -> dict[str, Any]:
    e = {
        "kind": "flow_run",
        "name": "My Flow",
        "state": "failed",
        "flow_run_id": "fr-1",
        "org_id": "org-1",
        "duration_s": 12,
        "failed_task": "load",
        "error": "connection refused",
        "link": "http://localhost:3000/flows/f/runs/fr-1",
    }
    e.update(over)
    return e


def test_notify_flow_run_sends_alert_email_with_mapped_fields():
    from app.chat.notify import notify_flow_run

    sender = NullSender()
    assert notify_flow_run(_flow_run_event(), channels=[EmailChannel(sender, recipient="ops@example.com")]) == 1
    sent = sender.sent[0]
    mapped = {"kind": "flow_run", "status": "failed", "name": "My Flow", "id": "fr-1",
              "org_id": "org-1", "error": "connection refused"}
    assert sent["subject"] == "[Nubi Alert] Flow run failed: My Flow"
    assert sent["body"] == format_alert_email_plain(mapped, cta_url=_CTA)
    assert sent["attachment_name"] == "alert.txt"
    assert sent["inline_images"] == inline_images()
    assert "Flow run failed</h1>" in sent["html"] and "fr-1" in sent["html"]


def test_notify_flow_run_watch_event_keeps_plain_send():
    from app.chat.notify import format_flow_alert, notify_flow_run

    sender = NullSender()
    event = {"kind": "watch", "name": "Revenue", "state": "breached", "error": "too high"}
    assert notify_flow_run(event, channels=[EmailChannel(sender, recipient="ops@example.com")]) == 1
    sent = sender.sent[0]
    assert sent["body"] == format_flow_alert(event)
    assert sent["html"] is None


def test_notify_flow_run_plain_only_channel_uses_send():
    from app.chat.notify import format_flow_alert, notify_flow_run

    class PlainOnly:
        def __init__(self):
            self.sent = []

        def send(self, text, image_png=None):
            self.sent.append(text)

    ch = PlainOnly()
    assert notify_flow_run(_flow_run_event(), channels=[ch]) == 1
    assert ch.sent == [format_flow_alert(_flow_run_event())]


def test_notify_flow_run_resolves_recipient_and_org_with_alert_sender():
    from app.chat import notify

    smtp = NullSender()  # stands in for the SMTP sender get_default_sender returns
    settings = SimpleNamespace(ALERT_EMAIL_RECIPIENT="ops@example.com", FRONTEND_URL="")
    with patch("app.config.get_settings", return_value=settings), patch(
        "app.jobs.report.get_default_sender", return_value=smtp
    ) as gds, patch.object(notify, "_org_integration_channels", return_value=[]) as org:
        assert notify.notify_flow_run(_flow_run_event(), config={"on": ["failed"]}) == 1
    gds.assert_called_once_with(purpose="alert")
    org.assert_called_once_with("org-1", smtp)
    assert smtp.sent[0]["to"] == "ops@example.com"
    assert smtp.sent[0]["html"]


def test_notify_flow_run_nothing_configured_is_noop():
    from app.chat import notify

    settings = SimpleNamespace(ALERT_EMAIL_RECIPIENT="")
    with patch("app.config.get_settings", return_value=settings), patch(
        "app.jobs.report.get_default_sender", return_value=NullSender()
    ), patch.object(notify, "_org_integration_channels", return_value=[]):
        assert notify.notify_flow_run(_flow_run_event(org_id=None), config={"on": ["failed"]}) == 0


# ── duplicate recipients (ALERT_EMAIL_RECIPIENT + org integration) ─────────


def test_dedupe_email_channels_keeps_first_per_recipient():
    from app.notify.channels import NullChannel, dedupe_email_channels

    s = NullSender()
    a = EmailChannel(s, recipient="Ops@Example.com")
    b = EmailChannel(s, recipient=" ops@example.com ")
    c = EmailChannel(s, recipient="other@example.com")
    other = NullChannel()
    assert dedupe_email_channels([a, other, b, c]) == [a, other, c]


def test_notify_alert_same_address_app_and_org_sends_once():
    from app.notify.alerts import _get_configured_channels

    smtp = NullSender()
    org_ch = EmailChannel(smtp, recipient="OPS@example.com")
    settings = SimpleNamespace(ALERT_EMAIL_RECIPIENT="ops@example.com")
    with patch("app.config.get_settings", return_value=settings), patch(
        "app.jobs.report.get_default_sender", return_value=smtp
    ), patch("app.notify.alerts._org_integration_channels", return_value=[org_ch]):
        channels = _get_configured_channels("org-1")
        notify_alert(_event(org_id="org-1"), channels=channels)
    assert len(channels) == 1
    assert len(smtp.sent) == 1


def test_notify_flow_run_same_address_app_and_org_sends_once():
    from app.chat import notify

    smtp = NullSender()
    org_ch = EmailChannel(smtp, recipient="ops@example.com")
    org_other = EmailChannel(smtp, recipient="team@example.com")
    settings = SimpleNamespace(ALERT_EMAIL_RECIPIENT="ops@example.com", FRONTEND_URL="")
    with patch("app.config.get_settings", return_value=settings), patch(
        "app.jobs.report.get_default_sender", return_value=smtp
    ), patch.object(notify, "_org_integration_channels", return_value=[org_ch, org_other]):
        assert notify.notify_flow_run(_flow_run_event(), config={"on": ["failed"]}) == 2
    assert sorted(m["to"] for m in smtp.sent) == ["ops@example.com", "team@example.com"]


# ── non-string event fields (e.g. numeric ids) still render HTML ───────────


def test_render_alert_email_non_string_name():
    html = render_alert_email(kind="flow_run", status="failed", name=42, run_id=7, org_id=9)
    assert "Flow run failed</h1>" in html
    assert "<title>Flow run failed: 42</title>" in html
    assert ">42</td>" in html and ">7</td>" in html and ">9</td>" in html


def test_send_alert_non_string_name_keeps_html():
    sent = _send(_event(name=42, id=7))
    assert sent["html"] and ">42</td>" in sent["html"]
    assert sent["subject"] == "[Nubi Alert] Flow run failed: 42"
    assert sent["body"].splitlines()[0] == "Flow run failed: 42"
