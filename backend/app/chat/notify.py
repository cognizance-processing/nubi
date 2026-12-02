"""Outbound notifications for Nubi — Prefect-style flow-run alerts.

This module is the notification sink for the chat/gateway domain.  Nubi is
embedded BI, not a chat-ops platform, so the app-settings channel resolution
here is intentionally email-only; per-org connected integrations
(``app.notify.integrations.channels_for_org``) are the extensible path for
anything else the embedding host wants to wire up.

Design
------
- **Lazy / config-driven.**  Channels are resolved from per-flow alert config,
  org-level defaults, and finally app settings.  When nothing is configured the
  module is a pure no-op (it never raises and never makes a network call).
- **Best-effort.**  Every send is wrapped so a delivery failure can never break
  the flow engine — the flow-run alert hook calls into here inside a broad
  ``try`` of its own as well (belt and braces).
- **Reuses the channel implementations** in ``app.notify.channels`` (Email /
  Null) so there is a single place that talks to the providers.

Alert config shape (per-flow, stored on ``flow["spec"]["alerts"]`` or
``flow["config"]["alerts"]``)::

    {
        "on": ["failed", "success"],   # which terminal states fire an alert
    }

Org-level defaults can be supplied by the caller (or, in future, a settings
table) and are merged underneath the per-flow config.

Public API
----------
- ``format_flow_alert(event) -> str``       Prefect-style alert text.
- ``resolve_alert_config(flow, org_defaults) -> dict``  merged alert config.
- ``should_alert(config, state) -> bool``   does *state* fire under *config*?
- ``channels_for(config) -> list[Channel]`` config-driven channel list.
- ``notify_flow_run(event, *, config, channels) -> int``  send; returns count.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

__all__ = [
    "format_flow_alert",
    "resolve_alert_config",
    "should_alert",
    "channels_for",
    "notify_flow_run",
    "DEFAULT_ALERT_EVENTS",
]

#: Terminal flow states that fire an alert when no explicit ``on`` is given.
DEFAULT_ALERT_EVENTS: tuple[str, ...] = ("failed", "timed_out")

# State → status mapping for normalisation (flow run states → alert statuses).
_STATE_ICONS = {
    "failed": ":red_circle:",
    "timed_out": ":warning:",
    "cancelled": ":grey_question:",
    "success": ":large_green_circle:",
}


# ---------------------------------------------------------------------------
# Formatter
# ---------------------------------------------------------------------------


def _fmt_duration(seconds: float | int | None) -> str:
    """Render a human-readable duration (e.g. ``1m 23s``) from *seconds*."""
    if seconds is None:
        return "unknown"
    try:
        secs = max(0, int(round(float(seconds))))
    except (TypeError, ValueError):
        return "unknown"
    if secs < 60:
        return f"{secs}s"
    minutes, rem = divmod(secs, 60)
    if minutes < 60:
        return f"{minutes}m {rem}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m"


def format_flow_alert(event: dict[str, Any]) -> str:
    """Render a concise, Prefect-style alert message for a flow run.

    Parameters
    ----------
    event:
        A dict with (all optional except ``state``)::

            {
                "kind": "flow_run",
                "name": "Daily ETL",
                "state": "failed" | "success" | "timed_out" | ...,
                "flow_run_id": "fr-001",
                "duration_s": 83,
                "link": "https://app.nubi.dev/flows/.../runs/...",
                "failed_task": "load_warehouse",
                "error": "connection refused",
                "org_id": "org-abc",
            }

    Returns
    -------
    str
        Chat-friendly Markdown text.
    """
    state = str(event.get("state") or "unknown").lower()
    name = event.get("name") or event.get("flow_name") or event.get("id") or "flow"
    icon = _STATE_ICONS.get(state, ":bell:")

    headline = f"{icon} *Flow {state.upper()}* — {name}"
    lines = [headline]

    run_id = event.get("flow_run_id") or event.get("id")
    if run_id:
        lines.append(f"*Run:* {run_id}")

    if event.get("duration_s") is not None:
        lines.append(f"*Duration:* {_fmt_duration(event.get('duration_s'))}")

    org_id = event.get("org_id")
    if org_id:
        lines.append(f"*Org:* {org_id}")

    failed_task = event.get("failed_task")
    if failed_task:
        lines.append(f"*Failed task:* {failed_task}")

    error = event.get("error")
    if error:
        lines.append(f"*Error:* {str(error)[:500]}")

    link = event.get("link")
    if link:
        lines.append(f"*Link:* {link}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Alert config resolution
# ---------------------------------------------------------------------------


def _coerce_alert_block(raw: Any) -> dict[str, Any]:
    """Coerce an ``alerts`` config value into a normalised dict.

    Accepts a dict (used directly), ``True``/``"all"`` (alert on every terminal
    state with defaults), a list of states (treated as the ``on`` list), or
    anything falsy (no alerting).
    """
    if isinstance(raw, dict):
        return dict(raw)
    if raw in (True, "all", "*"):
        return {"on": ["failed", "timed_out", "cancelled", "success"]}
    if isinstance(raw, (list, tuple, set)):
        return {"on": [str(s).lower() for s in raw]}
    return {}


def resolve_alert_config(
    flow: dict[str, Any] | None,
    org_defaults: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge per-flow and org-level alert config into a single dict.

    Precedence (highest first): per-flow ``spec.alerts`` / ``config.alerts`` →
    org-level defaults → empty.  Keys present on the flow override the org
    defaults; ``on`` is taken from whichever level defines it (flow first).

    Parameters
    ----------
    flow:
        The flow record (``{spec, config, ...}``) or ``None``.
    org_defaults:
        Org-level alert config dict (e.g. ``{"on": ["failed"]}``) or ``None``.

    Returns
    -------
    dict
        The merged alert config.  Empty dict ⇒ no alerting.
    """
    merged: dict[str, Any] = {}

    if org_defaults:
        merged.update(_coerce_alert_block(org_defaults))

    flow_alerts: Any = None
    if flow:
        spec = flow.get("spec") or {}
        config = flow.get("config") or {}
        if isinstance(spec, dict) and spec.get("alerts") is not None:
            flow_alerts = spec.get("alerts")
        elif isinstance(config, dict) and config.get("alerts") is not None:
            flow_alerts = config.get("alerts")

    if flow_alerts is not None:
        merged.update(_coerce_alert_block(flow_alerts))

    return merged


def should_alert(config: dict[str, Any], state: str) -> bool:
    """Return True when *state* should fire an alert under *config*.

    The set of alerting states is ``config["on"]`` when present (normalised to
    lowercase), else :data:`DEFAULT_ALERT_EVENTS`.  An empty/absent config never
    alerts (no-op when unconfigured).
    """
    if not config:
        return False
    on = config.get("on")
    if on is None:
        events = DEFAULT_ALERT_EVENTS
    else:
        events = tuple(str(s).lower() for s in on)
    return str(state or "").lower() in events


# ---------------------------------------------------------------------------
# Channel resolution
# ---------------------------------------------------------------------------


def channels_for(
    config: dict[str, Any], *, org_id: str | None = None, sender: Any = None
) -> list[Any]:
    """Build the list of delivery channels for *config*.

    Nubi ships email as its one app-settings channel (``ALERT_EMAIL_RECIPIENT``
    is resolved by ``app.notify.alerts``, not here — this dispatch path is
    purely additive on top of per-org connected integrations); everything else
    is the embedding host's responsibility.

    Per-org connected integrations — when *org_id* is given, every ENABLED
    integration the org connected (``org_integrations``) is appended via
    :func:`app.notify.integrations.channels_for_org`. When nothing is
    configured the result is an empty list ⇒ ``notify_flow_run`` becomes a
    no-op. *sender* (an ``EmailSender``) is handed to those email channels;
    ``None`` keeps the ``NullSender`` default.

    Returns
    -------
    list[Channel]
        Configured channels (never includes the placeholder ``NullChannel``).
    """
    channels: list[Any] = []

    # ── Per-org connected integrations ──────────────────────────────────────
    if org_id:
        channels.extend(_org_integration_channels(org_id, sender))

    return channels


def _org_integration_channels(org_id: str, sender: Any = None) -> list[Any]:
    """Resolve the org's connected-integration channels (best-effort, sync).

    ``channels_for_org`` is async; this helper runs it to completion so the
    synchronous ``channels_for`` callers (flow-run / watch dispatch) can include
    org integrations without an async signature change. Any failure (no event
    loop available in a weird context, DB error, …) degrades to an empty list —
    org integrations are strictly additive, never load-bearing.
    """
    import asyncio  # noqa: PLC0415

    from app.notify.integrations import channels_for_org  # noqa: PLC0415

    try:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            # No running loop — safe to drive the coroutine to completion.
            return asyncio.run(channels_for_org(org_id, sender=sender))
        # We are already inside a running loop (async caller invoked the sync
        # helper). Resolving here would require nesting; skip rather than risk a
        # deadlock — async callers should prefer awaiting channels_for_org.
        logger.debug(
            "channels_for: running loop present — skipping inline org integration "
            "resolution for org %s (use channels_for_org directly).",
            org_id,
        )
        return []
    except Exception as exc:  # noqa: BLE001 — org integrations are best-effort.
        logger.warning("channels_for: org integration resolution failed: %s", exc)
        return []


def _flow_alert_channels(config: dict[str, Any], org_id: Any) -> list[Any]:
    """Channels for a flow-run alert: ``ALERT_EMAIL_RECIPIENT`` + org integrations.

    Email goes through ``get_default_sender(purpose="alert")`` (SMTP when
    ``SMTP_HOST`` is set and ``EMAIL_ALLOWED_PURPOSES`` allows ``alert``, else
    a ``NullSender``). Best-effort: a sender/settings failure is logged and the
    org integrations are still resolved (with the ``NullSender`` default).
    """
    sender: Any = None
    channels: list[Any] = []
    try:
        from app.config import get_settings  # noqa: PLC0415
        from app.jobs.report import get_default_sender  # noqa: PLC0415
        from app.notify.channels import get_channel  # noqa: PLC0415

        sender = get_default_sender(purpose="alert")
        recipient = str(getattr(get_settings(), "ALERT_EMAIL_RECIPIENT", "") or "").strip()
        if recipient:
            channels.append(get_channel("email", {"recipient": recipient, "sender": sender}))
    except Exception as exc:  # noqa: BLE001 — alerts are best-effort.
        logger.warning("notify_flow_run: alert email sender/recipient setup failed: %s", exc)

    channels.extend(channels_for(config, org_id=str(org_id) if org_id else None, sender=sender))

    from app.notify.channels import dedupe_email_channels  # noqa: PLC0415

    # App recipient + org integration can be the same inbox: send once.
    return dedupe_email_channels(channels)


def _as_alert_event(event: dict[str, Any]) -> dict[str, Any]:
    """Map a flow-run alert event onto the ``notify_alert`` event shape.

    ``state`` → ``status``, ``flow_run_id`` → ``id``; ``name``, ``error`` and
    ``org_id`` carry over. Used for the alert email's subject, plain part and
    HTML card.
    """
    return {
        "kind": event.get("kind") or "flow_run",
        "status": event.get("state"),
        "name": event.get("name") or event.get("flow_name"),
        "id": event.get("flow_run_id") or event.get("id"),
        "org_id": event.get("org_id"),
        "error": event.get("error"),
    }


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------


def notify_flow_run(
    event: dict[str, Any],
    *,
    config: dict[str, Any] | None = None,
    channels: list[Any] | None = None,
    image_png: bytes | None = None,
) -> int:
    """Format *event* and deliver it to every configured channel.

    Best-effort: a failure in any single channel is logged and swallowed so it
    can never break the caller (the flow engine).  Returns the number of
    channels that accepted the message.

    Parameters
    ----------
    event:
        Flow-run event dict (see :func:`format_flow_alert`).
    config:
        Resolved alert config — used to build channels when *channels* is not
        given (currently only ``org_id``-driven org-integration resolution;
        see :func:`channels_for`).
    channels:
        Explicit channel list (used by tests).  When given, *config* is ignored
        for channel resolution.
    image_png:
        Optional PNG attachment.

    Returns
    -------
    int
        Count of channels that the message was sent to.
    """
    cfg = config or {}
    is_flow_run = (event.get("kind") or "flow_run") == "flow_run"
    if channels is not None:
        _channels = channels
    elif is_flow_run:
        _channels = _flow_alert_channels(cfg, event.get("org_id"))
    else:
        _channels = channels_for(cfg)
    if not _channels:
        logger.debug("notify_flow_run: no channels configured — no-op.")
        return 0

    text = format_flow_alert(event)
    alert_event = _as_alert_event(event) if is_flow_run else None
    sent = 0
    for ch in _channels:
        try:
            # Flow-run alerts go out as the branded HTML + plain alert email
            # (EmailChannel.send_alert); watch alerts and channels without
            # send_alert keep the plain ``send``.
            send_alert = getattr(ch, "send_alert", None) if alert_event else None
            if callable(send_alert):
                send_alert(alert_event, text, image_png)
            else:
                ch.send(text, image_png)
            sent += 1
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "notify_flow_run: channel %s failed to deliver: %s",
                type(ch).__name__,
                exc,
            )
    return sent
