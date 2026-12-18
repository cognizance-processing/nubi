"""Invoice email delivery.

Sends a generated invoice PDF to the customer.  Reuses the synchronous
:class:`app.jobs.report.EmailSender` protocol so billing and report emails
share one transport contract:

    sender.send(to, subject, body, attachment_name, attachment_data)

Transports
----------
``SmtpEmailSender`` — real delivery via ``smtplib`` (stdlib).  Used when
``settings.SMTP_HOST`` is configured.
``NullSender``      — in-memory no-op (from :mod:`app.jobs.report`); the default
                      in tests / local dev / OSS builds with no mail server.

:func:`get_default_sender` picks the transport from settings; :func:`send_invoice`
renders the subject, plain-text body and branded HTML body (core
``app.email.templates.render_invoice``) and dispatches the PDF as an attachment.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app.ee.billing.invoice import Invoice
from app.email.templates import inline_images, render_invoice
# The generic SMTP transport lives in OSS core (app.jobs.report); billing
# reuses it (EE may import core). Re-exported here for backward compatibility.
from app.jobs.report import (  # noqa: F401
    EmailSender,
    NullSender,
    SmtpEmailSender,
    get_default_sender,
)

logger = logging.getLogger("nubi.billing.invoice_email")


@dataclass(frozen=True)
class _Row:
    label: str  # display label, e.g. "VAT @ 15%"
    value: str
    plain: str  # exact plain-text prefix (alignment is historical; keep byte-identical)


@dataclass(frozen=True)
class _InvoiceFields:
    """Display strings shared by the plain-text and HTML invoice bodies."""

    paid: bool
    subject: str
    customer_name: str
    biz_name: str
    invoice_number: str
    period: str
    opener: str
    rows: list[_Row]  # summary rows above the total
    total: str
    wallet_note: str | None
    contact_email: str


def _invoice_fields(invoice: Invoice) -> _InvoiceFields:
    biz = invoice.business
    cur = "R" if invoice.currency == "ZAR" else invoice.currency + " "

    def money(amount: Any) -> str:
        return f"{cur}{amount:,.2f}".replace(",", " ")

    total = money(invoice.total_zar)
    period = (
        f"{invoice.period_start.strftime('%d %b %Y')} – "
        f"{invoice.period_end.strftime('%d %b %Y')}"
    )
    paid = invoice.status == "paid"
    if paid:
        subject = f"{biz.name} receipt {invoice.invoice_number} — {total} paid"
        opener = (
            f"Thanks — we've received your payment of {total} for your "
            f"{invoice.tier.capitalize()} plan."
        )
    else:
        subject = f"{biz.name} invoice {invoice.invoice_number} — {total} due"
        opener = (
            f"Here is your invoice for the {invoice.tier.capitalize()} plan, "
            f"totalling {total}."
        )

    rows = [
        _Row("Invoice number", invoice.invoice_number, "Invoice number : "),
        _Row("Billing period", period, "Billing period : "),
        _Row("Subtotal", money(invoice.subtotal_zar), "Subtotal       : "),
    ]
    if biz.is_vat_registered:
        vat_pct = (invoice.vat_rate * 100).normalize()
        rows.append(_Row(f"VAT @ {vat_pct}%", money(invoice.vat_amount_zar), f"VAT @ {vat_pct}%    : "))
    wallet_note = None
    if invoice.wallet_applied_zar and invoice.wallet_applied_zar > 0:
        wa = money(invoice.wallet_applied_zar)
        rows.append(_Row("Wallet credit", f"-{wa}", "Wallet credit  : "))
        wallet_note = (
            f"{wa} of prepaid wallet credit was applied to this invoice. "
            f"Wallet top-ups are charged without VAT, so VAT — where applicable — "
            f"is charged on your full usage and the credit reduces the amount due."
        )
    return _InvoiceFields(
        paid=paid,
        subject=subject,
        customer_name=invoice.customer_name,
        biz_name=biz.name,
        invoice_number=invoice.invoice_number,
        period=period,
        opener=opener,
        rows=rows,
        total=total,
        wallet_note=wallet_note,
        contact_email=biz.email,
    )


def _plain_body(f: _InvoiceFields) -> str:
    lines = [
        f"Hi{(' ' + f.customer_name) if f.customer_name else ''},",
        "",
        f.opener,
        "",
        *(row.plain + row.value for row in f.rows),
        f"Total          : {f.total}",
        "",
        "Your itemised invoice is attached as a PDF.",
    ]
    if f.wallet_note:
        lines.append(f"({f.wallet_note})")
    lines += [
        "",
        f"Questions? Just reply to this email or contact {f.contact_email}.",
        "",
        f"— {f.biz_name}",
    ]
    return "\n".join(lines)


def _html_body(f: _InvoiceFields, *, billing_url: str | None) -> str:
    return render_invoice(
        paid=f.paid,
        subject=f.subject,
        greeting_name=f.customer_name,
        biz_name=f.biz_name,
        invoice_number=f.invoice_number,
        period=f.period,
        opener=f.opener,
        rows=[(row.label, row.value) for row in f.rows],
        total=f.total,
        contact_email=f.contact_email,
        wallet_note=f.wallet_note,
        billing_url=billing_url,
    )


def _billing_url(settings: Any | None) -> str | None:
    if settings is None:
        from app.config import get_settings  # noqa: PLC0415

        settings = get_settings()
    base = (getattr(settings, "FRONTEND_URL", "") or "").strip().rstrip("/")
    return f"{base}/billing" if base else None


def _invoice_email_body(invoice: Invoice) -> tuple[str, str]:
    """Return (subject, plain-text body) for an invoice email."""
    fields = _invoice_fields(invoice)
    return fields.subject, _plain_body(fields)


def send_invoice(
    invoice: Invoice,
    pdf_bytes: bytes,
    *,
    sender: EmailSender | None = None,
    settings: Any | None = None,
) -> dict[str, Any]:
    """Email *invoice* (with its PDF attached) to the customer.

    Parameters
    ----------
    invoice:
        The invoice to send.  ``customer_email`` must be set.
    pdf_bytes:
        The rendered invoice PDF.
    sender:
        An :class:`EmailSender`; defaults to :func:`get_default_sender`.
    settings:
        App settings (for transport selection); defaults to the live singleton.

    Returns
    -------
    dict
        ``{to, subject, attachment_name, delivered}``.  ``delivered`` is
        ``False`` when a ``NullSender`` was used (no real transport configured).
    """
    from app.ee.billing.invoice_pdf import invoice_pdf_filename  # noqa: PLC0415

    if not invoice.customer_email:
        raise ValueError("invoice.customer_email is required to send an invoice")

    sender = sender or get_default_sender(settings, purpose="invoice")
    fields = _invoice_fields(invoice)
    subject = fields.subject
    filename = invoice.pdf_filename or invoice_pdf_filename(invoice)

    # The HTML part is a nicety: if it cannot be built, still send the plain
    # text + PDF rather than dropping the invoice email altogether.
    html: str | None
    images: dict[str, bytes] | None
    try:
        html = _html_body(fields, billing_url=_billing_url(settings))
        images = inline_images()
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Billing: invoice HTML render failed, sending plain text invoice=%s: %s",
            invoice.invoice_number, exc,
        )
        html = images = None

    sender.send(
        to=invoice.customer_email,
        subject=subject,
        body=_plain_body(fields),
        attachment_name=filename,
        attachment_data=pdf_bytes,
        html=html,
        inline_images=images,
    )
    return {
        "to": invoice.customer_email,
        "subject": subject,
        "attachment_name": filename,
        "delivered": not isinstance(sender, NullSender),
    }
