"""Invoice email: plain text is pinned; HTML part is branded, escaped, multipart."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.ee.billing.invoice import BusinessInfo, InvoiceLineItem, build_invoice
from app.ee.billing.invoice_email import _invoice_email_body, send_invoice
from app.email.templates import LOGO_CID, inline_images
from app.jobs.report import NullSender, SmtpEmailSender

PERIOD_START = datetime(2026, 5, 1, tzinfo=timezone.utc)
PERIOD_END = datetime(2026, 5, 31, tzinfo=timezone.utc)
SETTINGS = SimpleNamespace(FRONTEND_URL="https://app.example.com/")


def _vat_invoice(status: str = "pending", **kw):
    """ZAR, VAT-registered, R200 wallet credit, named customer."""
    biz = BusinessInfo(
        name=kw.pop("biz_name", "Nubi"), legal_name="Nubi (Pty) Ltd", reg_number="",
        vat_number="4567891234", vat_rate=Decimal("0.15"), address="",
        email="billing@nubi.io", website="", currency="ZAR",
    )
    inv = build_invoice(
        org_id="o1", tier="team", period_start=PERIOD_START, period_end=PERIOD_END,
        customer_email="ops@acme.io", customer_name=kw.pop("customer_name", "Acme Ops"),
        line_items=[
            InvoiceLineItem(description="Team plan", amount_zar=Decimal("1500.00"), kind="subscription"),
            # Same shape as run_billing_cycle: wallet credit is a negative line.
            InvoiceLineItem(description="Prepaid wallet credit applied", amount_zar=Decimal("-200.00"), kind="wallet"),
        ],
        business=biz, wallet_applied_zar=Decimal("200.00"), invoice_number="NUBI-2026-000042",
    )
    inv.status = status
    return inv


def _plain_invoice():
    """USD, not VAT-registered, no wallet credit, no customer name."""
    biz = BusinessInfo(
        name="Nubi", legal_name="Nubi", reg_number="", vat_number="", vat_rate=Decimal("0.15"),
        address="", email="billing@nubi.io", website="", currency="USD",
    )
    return build_invoice(
        org_id="o2", tier="pro", period_start=PERIOD_START, period_end=PERIOD_END,
        customer_email="x@y.io",
        line_items=[InvoiceLineItem(description="Pro plan", amount_zar=Decimal("49.00"), kind="subscription")],
        business=biz, invoice_number="NUBI-2026-000043",
    )


# ── plain text: byte-identical to the pre-HTML output ──────────────────────

_WALLET_NOTE = (
    "(R200.00 of prepaid wallet credit was applied to this invoice. Wallet top-ups are charged "
    "without VAT, so VAT — where applicable — is charged on your full usage and the credit "
    "reduces the amount due.)"
)
_VAT_TAIL = (
    "Invoice number : NUBI-2026-000042\n"
    "Billing period : 01 May 2026 – 31 May 2026\n"
    "Subtotal       : R1 500.00\n"
    "VAT @ 15%    : R225.00\n"
    "Wallet credit  : -R200.00\n"
    "Total          : R1 525.00\n"
    "\n"
    "Your itemised invoice is attached as a PDF.\n"
    f"{_WALLET_NOTE}\n"
    "\n"
    "Questions? Just reply to this email or contact billing@nubi.io.\n"
    "\n"
    "— Nubi"
)


def test_plain_due_with_vat_and_wallet_is_pinned():
    subject, body = _invoice_email_body(_vat_invoice("pending"))
    assert subject == "Nubi invoice NUBI-2026-000042 — R1 525.00 due"
    assert body == (
        "Hi Acme Ops,\n\nHere is your invoice for the Team plan, totalling R1 525.00.\n\n" + _VAT_TAIL
    )


def test_plain_paid_with_vat_and_wallet_is_pinned():
    subject, body = _invoice_email_body(_vat_invoice("paid"))
    assert subject == "Nubi receipt NUBI-2026-000042 — R1 525.00 paid"
    assert body == (
        "Hi Acme Ops,\n\nThanks — we've received your payment of R1 525.00 for your Team plan.\n\n"
        + _VAT_TAIL
    )


def test_plain_no_vat_no_wallet_non_zar_is_pinned():
    subject, body = _invoice_email_body(_plain_invoice())
    assert subject == "Nubi invoice NUBI-2026-000043 — USD 49.00 due"
    assert body == (
        "Hi,\n\nHere is your invoice for the Pro plan, totalling USD 49.00.\n\n"
        "Invoice number : NUBI-2026-000043\n"
        "Billing period : 01 May 2026 – 31 May 2026\n"
        "Subtotal       : USD 49.00\n"
        "Total          : USD 49.00\n"
        "\n"
        "Your itemised invoice is attached as a PDF.\n"
        "\n"
        "Questions? Just reply to this email or contact billing@nubi.io.\n"
        "\n"
        "— Nubi"
    )


# ── HTML part ───────────────────────────────────────────────────────────────


def _send(invoice, *, settings=SETTINGS):
    sender = NullSender()
    result = send_invoice(invoice, b"%PDF-1.4 fake", sender=sender, settings=settings)
    return result, sender.sent[0]


def _preheader(html: str) -> str:
    start = html.index('opacity:0;color:transparent;">') + len('opacity:0;color:transparent;">')
    return html[start : html.index("</div>", start)]


@pytest.mark.parametrize(
    ("status", "heading", "subject"),
    [
        ("pending", "Your Nubi invoice", "Nubi invoice NUBI-2026-000042 — R1 525.00 due"),
        ("paid", "Payment received", "Nubi receipt NUBI-2026-000042 — R1 525.00 paid"),
    ],
)
def test_send_invoice_paid_vs_due_html_and_subject(status, heading, subject):
    result, sent = _send(_vat_invoice(status))
    html = sent["html"]
    assert sent["subject"] == result["subject"] == subject
    assert f"<title>{subject}</title>" in html
    assert f">{heading}</h1>" in html
    assert sent["body"] == _invoice_email_body(_vat_invoice(status))[1]  # plain unchanged
    assert _preheader(html) and _preheader(html) != subject
    assert "PDF attached" in _preheader(html)


def test_send_invoice_html_has_logo_pdf_note_and_billing_cta():
    _, sent = _send(_vat_invoice())
    html = sent["html"]
    assert f'src="cid:{LOGO_CID}"' in html
    assert sent["inline_images"] == inline_images()
    assert "Your itemised invoice is attached as a PDF." in html
    assert 'href="https://app.example.com/billing"' in html  # trailing slash stripped
    assert ">View billing</a>" in html
    assert 'href="mailto:billing@nubi.io"' in html
    # attachment unchanged
    assert sent["attachment_name"].endswith(".pdf")
    assert sent["attachment_data"] == b"%PDF-1.4 fake"


def test_send_invoice_no_cta_without_frontend_url():
    _, sent = _send(_vat_invoice(), settings=SimpleNamespace(FRONTEND_URL=""))
    assert "View billing" not in sent["html"]
    assert "attached as a PDF" in sent["html"]


def test_html_vat_and_wallet_rows_only_when_applicable():
    _, with_both = _send(_vat_invoice())
    assert ">VAT @ 15%</td>" in with_both["html"]
    assert ">Wallet credit</td>" in with_both["html"]
    assert ">-R200.00</td>" in with_both["html"]
    assert "prepaid wallet credit was applied" in with_both["html"]

    _, neither = _send(_plain_invoice())
    html = neither["html"]
    assert "VAT @" not in html
    assert "Wallet credit" not in html
    assert "prepaid wallet credit" not in html
    assert ">USD 49.00</td>" in html
    assert ">Hi,</p>" in html  # no customer name


def test_html_escapes_customer_and_business_names():
    inv = _vat_invoice(customer_name='<script>alert("x")</script>', biz_name="A&B <Co>")
    _, sent = _send(inv)
    html = sent["html"]
    assert "<script>" not in html
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in html
    assert "A&amp;B &lt;Co&gt;" in html
    assert "A&B <Co>" not in html


# ── SMTP: HTML + inline logo + PDF on one message ──────────────────────────


def _capture_smtp(invoice) -> object:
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
        send_invoice(invoice, b"%PDF-1.4 fake", sender=sender, settings=SETTINGS)
    return captured["msg"]


def test_smtp_invoice_is_mixed_alternative_related_plus_pdf():
    inv = _vat_invoice("paid")
    msg = _capture_smtp(inv)
    assert msg.get_content_type() == "multipart/mixed"
    alternative, pdf = list(msg.iter_parts())

    assert alternative.get_content_type() == "multipart/alternative"
    plain, related = list(alternative.iter_parts())
    assert plain.get_content_type() == "text/plain"
    assert plain.get_content().rstrip("\n") == _invoice_email_body(inv)[1]
    assert related.get_content_type() == "multipart/related"
    html_part, logo = list(related.iter_parts())
    assert html_part.get_content_type() == "text/html"
    assert f'src="cid:{LOGO_CID}"' in html_part.get_content()
    assert logo["Content-ID"] == f"<{LOGO_CID}>"
    assert logo.get_content_disposition() == "inline"

    assert pdf.get_content_type() == "application/pdf"
    assert pdf.get_content_disposition() == "attachment"
    assert pdf.get_filename().endswith(".pdf")
    assert pdf.get_content() == b"%PDF-1.4 fake"
    assert msg["Subject"] == "Nubi receipt NUBI-2026-000042 — R1 525.00 paid"


# ── fallback: HTML failure still sends plain text + PDF ────────────────────


@pytest.mark.parametrize("target", ["render_invoice", "inline_images"])
def test_html_failure_falls_back_to_plain_with_pdf(target, caplog):
    inv = _vat_invoice()
    with patch(f"app.ee.billing.invoice_email.{target}", side_effect=OSError("logo missing")):
        result, sent = _send(inv)
    assert sent["html"] is None
    assert sent["inline_images"] is None
    assert sent["body"] == _invoice_email_body(inv)[1]
    assert sent["attachment_name"].endswith(".pdf")
    assert sent["attachment_data"] == b"%PDF-1.4 fake"
    assert result["subject"] == "Nubi invoice NUBI-2026-000042 — R1 525.00 due"
    assert "invoice HTML render failed" in caplog.text
