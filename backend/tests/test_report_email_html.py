"""Scheduled / flow report emails: multipart plain + branded HTML + attachment."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from app.email.templates import LOGO_CID, inline_images, render_report_email
from app.jobs.report import NullSender, SmtpEmailSender, send_report


def _target(**over: Any) -> dict[str, Any]:
    t = {
        "recipients": ["alice@example.com"],
        "subject": "Nubi Report: Sales",
        "body": "Weekly numbers.",
        "format": "csv",
    }
    t.update(over)
    return t


def _send(target: dict[str, Any], rendered: bytes | str = "a,b\n1,2\n") -> dict[str, Any]:
    sender = NullSender()
    send_report(sender, target, rendered)
    return sender.sent[0]


# ── render_report_email ────────────────────────────────────────────────────


def test_render_has_heading_logo_and_attachment_note():
    html = render_report_email(subject="S", body_plain="Hello", fmt="pdf")
    assert "Your report is ready" in html
    assert f'src="cid:{LOGO_CID}"' in html
    assert "report.pdf" in html
    assert "Open dashboard" not in html


def test_render_escapes_body_and_subject():
    html = render_report_email(
        subject="<b>Sub</b>",
        body_plain='<script>alert(1)</script> & "q"',
        fmt="csv",
    )
    assert "<script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;q&quot;" in html
    assert "<title>&lt;b&gt;Sub&lt;/b&gt;</title>" in html


def test_render_keeps_line_breaks_and_paragraphs():
    html = render_report_email(subject="S", body_plain="line1\nline2\r\n\r\npara2", fmt="csv")
    assert "line1<br>line2</p>" in html
    assert ">para2</p>" in html


def test_render_empty_body_still_has_attachment_note():
    html = render_report_email(subject="S", body_plain="", fmt="csv")
    assert "report.csv" in html


def test_render_dashboard_button_escapes_url():
    html = render_report_email(
        subject="S", body_plain="b", fmt="csv", dashboard_url="https://app.example/d/x?a=1&b=2"
    )
    assert "Open dashboard" in html
    assert 'href="https://app.example/d/x?a=1&amp;b=2"' in html


# ── send_report ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("fmt", ["csv", "pdf"])
def test_send_report_adds_html_and_logo(fmt):
    sent = _send(_target(format=fmt))
    assert sent["attachment_name"] == f"report.{fmt}"
    assert f"report.{fmt}" in sent["html"]
    assert sent["inline_images"] == inline_images()
    assert f'src="cid:{LOGO_CID}"' in sent["html"]


def test_send_report_dashboard_cta_from_board_id():
    # conftest sets FRONTEND_URL=http://localhost:3000
    sent = _send(_target(board_id="b-1"))
    assert 'href="http://localhost:3000/d/b-1"' in sent["html"]


def test_send_report_no_cta_without_board_id():
    assert "Open dashboard" not in _send(_target())["html"]


def test_send_report_no_cta_without_frontend_url():
    with patch("app.config.get_settings", return_value=type("S", (), {"FRONTEND_URL": ""})()):
        sent = _send(_target(board_id="b-1"))
    assert sent["html"] and "Open dashboard" not in sent["html"]


# ── fallback: HTML failure still sends plain text + attachment ─────────────


@pytest.mark.parametrize("target", ["render_report_email", "inline_images"])
def test_html_failure_falls_back_to_plain_with_attachment(target, caplog):
    t = _target(format="pdf", body="Plain body", board_id="b-9")
    with patch(f"app.jobs.report.{target}", side_effect=OSError("logo missing")):
        sent = _send(t, rendered=b"%PDF-1.4 fake")
    assert sent["html"] is None
    assert sent["inline_images"] is None
    assert sent["subject"] == "Nubi Report: Sales"
    assert sent["body"] == "Plain body"
    assert sent["attachment_name"] == "report.pdf"
    assert sent["attachment_data"] == b"%PDF-1.4 fake"
    assert "HTML render failed" in caplog.text
    assert "board=b-9 recipients=1" in caplog.text


# ── default body when the job sets none ────────────────────────────────────


@pytest.mark.parametrize("body", ["", "   \n  "])
def test_empty_body_uses_default_line_in_plain_and_html(body):
    sent = _send(_target(body=body, board_name='Sales & "Ops"'))
    expected = 'Here is your scheduled Nubi report for "Sales & "Ops"".'
    assert sent["body"] == expected
    assert "Here is your scheduled Nubi report for &quot;Sales &amp; &quot;Ops&quot;&quot;." in sent["html"]


def test_empty_body_without_board_name():
    sent = _send(_target(body=""))
    assert sent["body"] == "Here is your scheduled Nubi report."
    assert "Here is your scheduled Nubi report." in sent["html"]


def test_custom_body_is_not_replaced():
    sent = _send(_target(body="Custom note", board_name="Sales"))
    assert sent["body"] == "Custom note"
    assert "scheduled Nubi report" not in sent["html"]


# ── SMTP: alternative(plain, related(html, logo)) + attachment ─────────────


def _capture_smtp(target: dict[str, Any], rendered: bytes | str) -> Any:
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
        send_report(sender, target, rendered)
    return captured["msg"]


@pytest.mark.parametrize(
    ("fmt", "rendered", "ctype"),
    [("pdf", b"%PDF-1.4 fake", "application/pdf"), ("csv", "a,b\n1,2\n", "application/octet-stream")],
)
def test_smtp_report_is_mixed_alternative_related_plus_attachment(fmt, rendered, ctype):
    msg = _capture_smtp(_target(format=fmt, board_id="b-1"), rendered)
    assert msg.get_content_type() == "multipart/mixed"
    assert msg["Subject"] == "Nubi Report: Sales"
    alternative, attachment = list(msg.iter_parts())

    assert alternative.get_content_type() == "multipart/alternative"
    plain, related = list(alternative.iter_parts())
    assert plain.get_content_type() == "text/plain"
    assert plain.get_content().rstrip("\n") == "Weekly numbers."
    assert related.get_content_type() == "multipart/related"
    html_part, logo = list(related.iter_parts())
    assert html_part.get_content_type() == "text/html"
    assert f'src="cid:{LOGO_CID}"' in html_part.get_content()
    assert logo["Content-ID"] == f"<{LOGO_CID}>"
    assert logo.get_content_disposition() == "inline"

    assert attachment.get_content_type() == ctype
    assert attachment.get_content_disposition() == "attachment"
    assert attachment.get_filename() == f"report.{fmt}"
    expected = rendered.encode("utf-8") if isinstance(rendered, str) else rendered
    assert attachment.get_payload(decode=True) == expected
