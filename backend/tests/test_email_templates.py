"""HTML transactional email: templates escape input; SMTP sends multipart."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from app.email.templates import (
    LOGO_CID,
    inline_images,
    render_org_invite,
    render_password_reset,
    with_article,
)
from app.jobs.report import NullSender, SmtpEmailSender

RESET_LINK = "https://app.example.com/reset-password#token=abc_DEF-123"
INVITE_LINK = "https://app.example.com/invite/tok_456"


def test_reset_html_has_cta_and_ttl():
    html = render_password_reset(RESET_LINK, minutes=30)
    assert f'href="{RESET_LINK}"' in html
    assert "30 minutes" in html
    assert "<title>Reset your Nubi password</title>" in html


def test_invite_html_has_cta_org_role_and_inviter():
    html = render_org_invite(INVITE_LINK, org_name="Acme", role="admin", inviter="Boss")
    assert f'href="{INVITE_LINK}"' in html
    assert "<strong>Acme</strong>" in html
    assert "as an admin" in html
    assert "Boss invited you" in html


@pytest.mark.parametrize(
    "role,expected",
    [("owner", "an owner"), ("admin", "an admin"), ("member", "a member"), ("viewer", "a viewer")],
)
def test_with_article(role, expected):
    assert with_article(role) == expected


def test_header_logo_is_inline_cid_image_with_alt():
    for html in (
        render_password_reset(RESET_LINK, minutes=30),
        render_org_invite(INVITE_LINK, org_name="Acme", role="member", inviter="Boss"),
    ):
        assert f'src="cid:{LOGO_CID}"' in html
        assert 'alt="Nubi"' in html
    png = inline_images()[LOGO_CID]
    assert png.startswith(b"\x89PNG\r\n\x1a\n")


def test_invite_html_defaults_inviter():
    html = render_org_invite(INVITE_LINK, org_name="Acme", role="member", inviter="")
    assert "Someone invited you" in html


def test_invite_html_escapes_user_input():
    evil = '<script>alert("x")</script> & co'
    html = render_org_invite(INVITE_LINK, org_name=evil, role="<b>r</b>", inviter=evil)
    assert "<script>" not in html
    assert "<b>r</b>" not in html
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; co" in html


def test_link_is_escaped_once_in_attribute_and_fallback():
    link = 'https://app.example.com/invite/a&b"c'
    html = render_org_invite(link, org_name="Acme", role="member", inviter="Boss")
    escaped = "https://app.example.com/invite/a&amp;b&quot;c"
    assert html.count(f'href="{escaped}"') == 2  # button + fallback
    assert f">{escaped}</a>" in html
    assert "&amp;amp;" not in html  # no double-encoding


def test_preheader_differs_from_subject():
    for html, subject in (
        (render_password_reset(RESET_LINK, minutes=30), "Reset your Nubi password"),
        (
            render_org_invite(INVITE_LINK, org_name="Acme", role="member", inviter="Boss"),
            "You're invited to join Acme on Nubi",
        ),
    ):
        start = html.index('opacity:0;color:transparent;">') + len('opacity:0;color:transparent;">')
        preheader = html[start : html.index("</div>", start)]
        assert preheader and preheader != subject


def test_null_sender_records_html():
    sender = NullSender()
    sender.send("a@example.com", "s", "plain", html="<p>hi</p>")
    sender.send("b@example.com", "s", "plain")
    assert sender.sent[0]["html"] == "<p>hi</p>"
    assert sender.sent[1]["html"] is None


def _capture_smtp_message(**send_kwargs):
    captured = {}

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
        sender.send("to@example.com", "Subject", "plain body", **send_kwargs)
    return captured["msg"]


def test_smtp_sends_multipart_alternative_when_html_given():
    html = render_password_reset(RESET_LINK, minutes=30)
    msg = _capture_smtp_message(html=html)
    assert msg.get_content_type() == "multipart/alternative"
    parts = list(msg.iter_parts())
    assert [p.get_content_type() for p in parts] == ["text/plain", "text/html"]
    assert parts[0].get_content().strip() == "plain body"
    assert f'href="{RESET_LINK}"' in parts[1].get_content()


def test_smtp_inline_images_make_html_multipart_related():
    html = render_password_reset(RESET_LINK, minutes=30)
    msg = _capture_smtp_message(html=html, inline_images=inline_images())
    assert msg.get_content_type() == "multipart/alternative"
    plain, related = list(msg.iter_parts())
    assert plain.get_content_type() == "text/plain"
    assert related.get_content_type() == "multipart/related"
    html_part, image = list(related.iter_parts())
    assert html_part.get_content_type() == "text/html"
    assert f'src="cid:{LOGO_CID}"' in html_part.get_content()
    assert image.get_content_type() == "image/png"
    assert image["Content-ID"] == f"<{LOGO_CID}>"
    assert image.get_content_disposition() == "inline"  # not listed as an attachment
    assert image.get_filename() == "nubi-logo.png"
    assert image.get_content() == inline_images()[LOGO_CID]


def test_smtp_plain_only_without_html():
    msg = _capture_smtp_message()
    assert msg.get_content_type() == "text/plain"
    assert msg.get_content().strip() == "plain body"
