"""Notification channel implementations for Nubi.

Provides a ``Channel`` interface with two implementations:
- ``NullChannel``  — records sends in memory; no network (tests / unconfigured).
- ``EmailChannel`` — reuses the ``EmailSender`` protocol from jobs.report.

Nubi is embedded BI, not a chat-ops platform — the host application owns its
own notification/chat integrations. Email (scheduled reports + alerts) is the
one outbound channel Nubi ships; everything else is a no-op ``NullChannel``.

Factory
-------
get_channel(kind, config) -> Channel
    Return the appropriate Channel implementation for *kind*, initialised from
    the *config* dict.  Falls back to ``NullChannel`` when credentials are absent
    or *kind* is not ``"email"``.

All network calls are lazy (inside ``send``); the module-level import does no I/O.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

__all__ = [
    "Channel",
    "NullChannel",
    "EmailChannel",
    "get_channel",
    "ChannelError",
    "dedupe_email_channels",
]


# ---------------------------------------------------------------------------
# Custom exception
# ---------------------------------------------------------------------------


class ChannelError(RuntimeError):
    """Raised when a channel fails to deliver a message."""


# ---------------------------------------------------------------------------
# Channel Protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class Channel(Protocol):
    """Minimal interface for delivering alert/notification messages.

    Implementations are responsible for platform-specific serialisation.
    ``send`` should raise ``ChannelError`` if delivery fails after retries.
    """

    def send(self, text: str, image_png: bytes | None = None) -> None:
        """Deliver *text* (and optionally an *image_png* attachment).

        Parameters
        ----------
        text:
            Formatted alert or notification text (plain-text or Markdown).
        image_png:
            Optional PNG chart image bytes to attach.
        """
        ...  # pragma: no cover


# ---------------------------------------------------------------------------
# NullChannel — for tests and unconfigured environments
# ---------------------------------------------------------------------------


class NullChannel:
    """Records all sends in memory.  No network calls.

    Attributes
    ----------
    sent:
        List of ``{"text": ..., "image_png": ...}`` dicts in send order.
    """

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send(self, text: str, image_png: bytes | None = None) -> None:
        """Record the send without making any network call."""
        self.sent.append({"text": text, "image_png": image_png})
        logger.debug("NullChannel.send: %r", text[:120] if len(text) > 120 else text)


# ---------------------------------------------------------------------------
# EmailChannel — wraps EmailSender from jobs.report
# ---------------------------------------------------------------------------


class EmailChannel:
    """Deliver alert messages via email using the EmailSender protocol.

    Parameters
    ----------
    sender:
        Any ``EmailSender``-compatible object (e.g. ``NullSender``).
    recipient:
        Destination email address.
    subject_prefix:
        Prefix for the email subject line (default: ``"[Nubi Alert]"``).
    """

    def __init__(
        self,
        sender: Any,
        *,
        recipient: str = "",
        subject_prefix: str = "[Nubi Alert]",
    ) -> None:
        self.sender = sender
        self.recipient = recipient
        self.subject_prefix = subject_prefix

    def send(self, text: str, image_png: bytes | None = None) -> None:
        """Send an alert email to the configured *recipient*."""
        if not self.recipient:
            logger.warning("EmailChannel.send called but recipient is not set.")
            return

        # Use the first line of text as the subject suffix.
        first_line = text.splitlines()[0][:80] if text else "Alert"
        subject = f"{self.subject_prefix} {first_line}"

        if image_png is not None:
            self.sender.send(
                to=self.recipient,
                subject=subject,
                body=text,
                attachment_name="chart.png",
                attachment_data=image_png,
            )
        else:
            self.sender.send(
                to=self.recipient,
                subject=subject,
                body=text,
                attachment_name="alert.txt",
                attachment_data=text.encode("utf-8"),
            )

    def send_alert(
        self, event: dict[str, Any], text: str, image_png: bytes | None = None
    ) -> None:
        """Send an alert *event* as multipart HTML + plain text.

        Subject, plain part (also the ``alert.txt`` attachment) and HTML card
        are all built from the structured *event* fields, with no chat markup.
        *text* (``format_alert_text(event)``) is used only if the plain part
        cannot be built, so delivery never depends on the email formatting. If
        the HTML cannot be built the email still goes out as plain text.
        ``notify_alert`` calls this instead of ``send`` when a channel has it.
        """
        if not self.recipient:
            logger.warning("EmailChannel.send_alert called but recipient is not set.")
            return

        from app.email.templates import (  # noqa: PLC0415
            alert_headline,
            format_alert_email_plain,
            inline_images,
            render_alert_email,
        )

        # Header values cannot hold CR/LF (SMTP would raise and drop the alert),
        # so collapse all whitespace in the event-derived parts to single spaces.
        label = _one_line(event.get("name") or event.get("id") or "unknown")
        headline = _one_line(alert_headline(event.get("kind"), event.get("status")))
        subject = f"{self.subject_prefix} {headline}: {label}"[:160]
        cta_url = _flows_url()
        try:
            text = format_alert_email_plain(event, cta_url=cta_url)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Alert email plain text failed, using alert text kind=%s id=%s status=%s: %s",
                event.get("kind"), event.get("id"), event.get("status"), exc,
            )

        html: str | None = None
        images: dict[str, bytes] | None = None
        try:
            html = render_alert_email(
                kind=event.get("kind"),
                status=event.get("status"),
                name=event.get("name"),
                run_id=event.get("id"),
                org_id=event.get("org_id"),
                error=event.get("error"),
                cta_url=cta_url,
            )
            images = inline_images()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Alert email HTML render failed, sending plain text kind=%s id=%s status=%s: %s",
                event.get("kind"), event.get("id"), event.get("status"), exc,
            )
            html = images = None

        if image_png is not None:
            name, data = "chart.png", image_png
        else:
            name, data = "alert.txt", text.encode("utf-8")
        self.sender.send(
            to=self.recipient,
            subject=subject,
            body=text,
            attachment_name=name,
            attachment_data=data,
            html=html,
            inline_images=images,
        )


def dedupe_email_channels(channels: list[Any]) -> list[Any]:
    """Drop ``EmailChannel``s whose recipient an earlier one already covers.

    ``ALERT_EMAIL_RECIPIENT`` and an org's email integration can name the same
    address; without this, one alert sends that inbox two identical emails.
    Recipients compare trimmed and case-insensitively; the first channel wins
    (order is kept). Other channel types pass through untouched.
    """
    seen: set[str] = set()
    out: list[Any] = []
    for ch in channels:
        if isinstance(ch, EmailChannel):
            key = (ch.recipient or "").strip().casefold()
            if key in seen:
                logger.debug("alert channels: duplicate email recipient skipped")
                continue
            seen.add(key)
        out.append(ch)
    return out


def _one_line(value: Any) -> str:
    """*value* as one line: runs of whitespace (incl. CR/LF) become one space."""
    return " ".join(str(value).split())


def _flows_url() -> str | None:
    """``FRONTEND_URL/flows``, or ``None`` when no base URL is configured."""
    try:
        from app.config import get_settings  # noqa: PLC0415

        base = str(getattr(get_settings(), "FRONTEND_URL", "") or "").strip().rstrip("/")
    except Exception:  # noqa: BLE001
        return None
    return f"{base}/flows" if base else None


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def get_channel(kind: str, config: dict[str, Any]) -> Channel:
    """Return a Channel implementation for *kind*, configured from *config*.

    Supported kinds
    ---------------
    ``"email"``
        Requires ``recipient``; uses ``NullSender`` when no real sender is
        supplied in ``config["sender"]``.
    ``"null"`` (or any unknown/unsupported kind)
        Returns a ``NullChannel``.  Nubi ships email as its one outbound
        channel — the embedding host owns any chat/Slack-style notifications.

    Parameters
    ----------
    kind:
        Channel type identifier: ``"email"`` or ``"null"``.
    config:
        Dict of channel-specific configuration values (see above).

    Returns
    -------
    Channel
        An initialised channel object.
    """
    kind = (kind or "").lower().strip()

    if kind == "email":
        from app.jobs.report import NullSender  # lazy local import

        sender = config.get("sender") or NullSender()
        recipient = config.get("recipient") or ""
        subject_prefix = config.get("subject_prefix") or "[Nubi Alert]"
        return EmailChannel(sender=sender, recipient=recipient, subject_prefix=subject_prefix)

    # null / unknown
    return NullChannel()
