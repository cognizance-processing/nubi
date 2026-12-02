"""HTML bodies for transactional email.

Each ``render_*`` function returns the ``text/html`` part of a
``multipart/alternative`` message; the caller still sends its plain-text body
as the ``text/plain`` part. Layout is table-based with inline styles so it
renders in mail clients that strip ``<style>`` blocks. Every dynamic value is
HTML-escaped exactly once, here.

The header logo is an inline image referenced as ``cid:`` + :data:`LOGO_CID`;
pass :func:`inline_images` to the sender so it travels inside the message
(``multipart/related``) rather than being fetched from a URL.
"""

from __future__ import annotations

from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any

#: Content-ID of the header logo (RFC 2392 ``id-left@id-right`` form).
LOGO_CID = "nubi-logo@nubi.email"
# [mark]ubi lockup, rendered from public/brand/nubi-lockup.svg at 2x (150x54).
_LOGO_PATH = Path(__file__).parent / "assets" / "nubi-lockup@2x.png"
_LOGO_W, _LOGO_H = 75, 27  # display size: brand README header size 26

# Design tokens (light), from src/index.css.
_INK = "#0b0c0e"
_MUTED = "#4f545e"
_ACCENT = "#1f4fd1"
_FRAME = "#eceef1"
_SHEET = "#ffffff"
_RULE = "#e3e5e9"
_FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"


@lru_cache(maxsize=1)
def logo_png() -> bytes:
    """PNG bytes of the header logo."""
    return _LOGO_PATH.read_bytes()


def inline_images() -> dict[str, bytes]:
    """Inline PNGs the rendered HTML references, keyed by Content-ID."""
    return {LOGO_CID: logo_png()}


def with_article(word: str) -> str:
    """``"admin"`` -> ``"an admin"``, ``"member"`` -> ``"a member"``.

    Goes by the first letter, which is right for the org roles (owner, admin,
    member, viewer).
    """
    return f"{'an' if word[:1].lower() in 'aeiou' else 'a'} {word}"


def _layout(*, title: str, preheader: str, body_html: str) -> str:
    """Wrap *body_html* (already escaped) in the shared card layout."""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>{escape(title)}</title>
</head>
<body style="margin:0;padding:0;background-color:{_FRAME};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:{_FRAME};">
<tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:560px;background-color:{_SHEET};border:1px solid {_RULE};border-radius:2px;">
<tr><td style="padding:24px 32px;border-bottom:1px solid {_RULE};font-family:{_FONT};font-size:18px;font-weight:700;letter-spacing:-0.01em;color:{_INK};"><img src="cid:{LOGO_CID}" width="{_LOGO_W}" height="{_LOGO_H}" alt="Nubi" style="display:block;border:0;outline:none;text-decoration:none;width:{_LOGO_W}px;height:{_LOGO_H}px;font-family:{_FONT};font-size:18px;font-weight:700;color:{_INK};"></td></tr>
<tr><td style="padding:32px;font-family:{_FONT};font-size:15px;line-height:1.6;color:{_INK};">
{body_html}
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""


def _p(html_text: str, *, muted: bool = False) -> str:
    color = _MUTED if muted else _INK
    size = "13px" if muted else "15px"
    return f'<p style="margin:0 0 16px;font-size:{size};color:{color};">{html_text}</p>'


def _button(href: str, label: str) -> str:
    """Ink CTA button plus the raw URL as a copyable fallback.

    *href* is the raw URL; it is escaped once for both the attribute and the
    visible fallback text.
    """
    url = escape(href, quote=True)
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 24px;">'
        f'<tr><td style="background-color:{_INK};border-radius:2px;">'
        f'<a href="{url}" style="display:inline-block;padding:12px 20px;font-family:{_FONT};'
        f'font-size:15px;font-weight:600;color:#ffffff;text-decoration:none;">{escape(label)}</a>'
        "</td></tr></table>"
        + _p(
            "Or paste this link into your browser:<br>"
            f'<a href="{url}" style="color:{_ACCENT};word-break:break-all;">{url}</a>',
            muted=True,
        )
    )


def render_password_reset(link: str, *, minutes: int) -> str:
    """HTML part of the password-reset email."""
    body = (
        f'<h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;color:{_INK};">Reset your password</h1>'
        + _p("Someone asked to reset the password of the Nubi account with this email address.")
        + _p(f"To choose a new password, open this link within {int(minutes)} minutes.")
        + _button(link, "Choose a new password")
        + _p(
            "The link works once. If you did not ask for this, ignore this email; "
            "your password has not changed.",
            muted=True,
        )
    )
    return _layout(
        title="Reset your Nubi password",
        preheader=f"This link works once and expires in {int(minutes)} minutes.",
        body_html=body,
    )


def _summary_table(rows: list[tuple[str, str]], *, total: tuple[str, str]) -> str:
    """Two-column label/value table; *total* is the bold last row."""

    def row(label: str, value: str, *, strong: bool = False) -> str:
        weight = "font-weight:700;" if strong else ""
        top = f"border-top:1px solid {_RULE};" if strong else ""
        cell = f"padding:6px 0;font-family:{_FONT};font-size:14px;{weight}{top}"
        return (
            f'<tr><td style="{cell}color:{_MUTED if not strong else _INK};">{escape(label)}</td>'
            f'<td align="right" style="{cell}color:{_INK};white-space:nowrap;">{escape(value)}</td></tr>'
        )

    body = "".join(row(label, value) for label, value in rows) + row(*total, strong=True)
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="margin:0 0 24px;">{body}</table>'
    )


def render_invoice(
    *,
    paid: bool,
    subject: str,
    greeting_name: str,
    biz_name: str,
    invoice_number: str,
    period: str,
    opener: str,
    rows: list[tuple[str, str]],
    total: str,
    contact_email: str,
    wallet_note: str | None = None,
    billing_url: str | None = None,
) -> str:
    """HTML part of the invoice (amount due) or receipt (paid) email.

    Every argument is already formatted for display (EE builds them from the
    invoice, so core never imports ``app.ee``); they are HTML-escaped here.
    *rows* are the summary lines above the total, as ``(label, value)``.
    """
    heading = "Payment received" if paid else f"Your {biz_name} invoice"
    kind = "Receipt" if paid else "Invoice"
    greeting = f"Hi {greeting_name}," if greeting_name else "Hi,"
    contact = escape(contact_email)
    body = (
        f'<h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;color:{_INK};">{escape(heading)}</h1>'
        + _p(escape(greeting))
        + _p(escape(opener))
        + _summary_table(rows, total=("Total", total))
        + _p("Your itemised invoice is attached as a PDF.")
        + (_p(escape(wallet_note), muted=True) if wallet_note else "")
        + (_button(billing_url, "View billing") if billing_url else "")
        + _p(
            "Questions? Just reply to this email or contact "
            f'<a href="mailto:{escape(contact_email, quote=True)}" style="color:{_ACCENT};">{contact}</a>.',
            muted=True,
        )
    )
    return _layout(
        title=subject,
        preheader=f"{kind} {invoice_number} for {period}. PDF attached.",
        body_html=body,
    )


def _text_paragraphs(text: str) -> str:
    """Plain *text* as escaped ``<p>`` blocks: blank lines split paragraphs,
    single newlines become ``<br>``."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks = [b.strip("\n") for b in text.split("\n\n") if b.strip()]
    return "".join(_p("<br>".join(escape(line) for line in b.split("\n"))) for b in blocks)


def render_report_email(
    *,
    subject: str,
    body_plain: str,
    fmt: str,
    dashboard_url: str | None = None,
) -> str:
    """HTML part of a scheduled / flow report email.

    *body_plain* is the job's plain-text body (often user-written); it is
    treated as text, HTML-escaped, with line breaks kept. *dashboard_url*, when
    given, adds an "Open dashboard" button.
    """
    attachment = f"report.{fmt}"
    body = (
        f'<h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;color:{_INK};">Your report is ready</h1>'
        + _text_paragraphs(body_plain)
        + _p(f"Report attached as <strong>{escape(attachment)}</strong>.")
        + (_button(dashboard_url, "Open dashboard") if dashboard_url else "")
    )
    return _layout(
        title=subject,
        preheader=f"{attachment} attached.",
        body_html=body,
    )


_ALERT_STATUS_WORDS = {
    "failed": "failed",
    "timed_out": "timed out",
    "error": "errored",
    "cancelled": "was cancelled",
}


def alert_headline(kind: str | None, status: str | None) -> str:
    """``"Flow run failed"`` from an alert event's *kind* and *status*.

    Shared by the alert email subject and HTML heading so they cannot drift.
    """
    what = (str(kind or "") or "run").replace("_", " ").strip().capitalize()
    raw = str(status or "").strip().lower()
    word = _ALERT_STATUS_WORDS.get(raw) or (raw.replace("_", " ") or "needs attention")
    return f"{what} {word}"


def format_alert_email_plain(event: dict[str, Any], *, cta_url: str | None = None) -> str:
    """Plain-text part (and ``alert.txt``) of an alert email.

    Built from the same structured *event* fields as the subject and
    :func:`render_alert_email`, with no chat markup. *error* is capped at 500
    characters.
    """
    status = event.get("status")
    run_id = event.get("id")
    label = str(event.get("name") or run_id or "unknown")
    lines = [
        f"{alert_headline(event.get('kind'), status)}: {label}",
        "",
        f"Name: {label}",
        f"Status: {status or 'unknown'}",
    ]
    if run_id:
        lines.append(f"Run ID: {run_id}")
    if event.get("org_id"):
        lines.append(f"Org: {event['org_id']}")
    error = str(event.get("error") or "")[:500]
    if error.strip():
        lines += ["", "Error:", error]
    if cta_url:
        lines += ["", f"Open flows: {cta_url}"]
    return "\n".join(lines)


def render_alert_email(
    *,
    kind: str | None,
    status: str | None,
    name: str | None,
    run_id: str | None = None,
    org_id: str | None = None,
    error: str | None = None,
    cta_url: str | None = None,
) -> str:
    """HTML part of an alert email (flow / task / job failure).

    Every field comes from the event and is HTML-escaped here. *error* is
    capped at 500 characters, like the plain-text alert. *cta_url*, when given,
    adds an "Open flows" button.
    """
    headline = alert_headline(kind, status)
    label = str(name or run_id or "unknown")
    rows = [("Name", label), ("Status", str(status or "unknown"))]
    if run_id:
        rows.append(("Run ID", str(run_id)))
    if org_id:
        rows.append(("Org", str(org_id)))
    cell = f"padding:6px 0;font-family:{_FONT};font-size:14px;vertical-align:top;"
    table = (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 24px;">'
        + "".join(
            f'<tr><td style="{cell}color:{_MUTED};width:96px;">{escape(label)}</td>'
            f'<td style="{cell}color:{_INK};word-break:break-all;">{escape(value)}</td></tr>'
            for label, value in rows
        )
        + "</table>"
    )
    err = str(error or "")[:500]
    body = (
        f'<h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;color:{_INK};">{escape(headline)}</h1>'
        + table
        + (_p("<strong>Error</strong><br>" + "<br>".join(escape(line) for line in err.splitlines())) if err.strip() else "")
        + (_button(cta_url, "Open flows") if cta_url else "")
    )
    return _layout(
        title=f"{headline}: {label}",
        preheader=f"{headline}: {label}",
        body_html=body,
    )


def invite_when_clause(expires_at: str | None) -> str:
    """``"before March 3, 2027 (UTC)"`` from *expires_at*, else ``"within 14 days"``.

    Shared by the plain-text and HTML invite bodies so they cannot drift.
    """
    when = "within 14 days"
    if expires_at:
        from datetime import datetime, timezone

        try:
            dt = datetime.fromisoformat(str(expires_at)).astimezone(timezone.utc)
            when = f"before {dt.strftime('%B')} {dt.day}, {dt.year} (UTC)"
        except ValueError:
            pass
    return when


def render_org_invite(
    link: str, *, org_name: str, role: str, inviter: str, expires_at: str | None = None
) -> str:
    """HTML part of the org member invite email.

    *inviter* and *org_name* should already be cleaned for display (the caller
    runs them through ``_email_display``); they are HTML-escaped here.
    """
    who = escape(inviter or "Someone")
    org = escape(org_name)
    when = invite_when_clause(expires_at)
    body = (
        f'<h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;color:{_INK};">Join {org} on Nubi</h1>'
        + _p(f"{who} invited you to join <strong>{org}</strong> on Nubi as {escape(with_article(role))}.")
        + _p(
            f"To accept, open this link {escape(when)} and sign in (or create an "
            "account) with this email address."
        )
        + _button(link, "Accept invite")
        + _p("If you did not expect this invite, you can ignore this email.", muted=True)
    )
    return _layout(
        title=f"You're invited to join {org_name} on Nubi",
        preheader=f"Accept {when} using this email address.",
        body_html=body,
    )
