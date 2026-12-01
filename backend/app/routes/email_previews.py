"""Dev-only preview of transactional emails (HTML + plain text).

GET /dev/email-previews        List the templates that can be previewed.
GET /dev/email-previews/{id}   ``{subject, html, text}`` built from sample data.

Renders the same templates the real sends use; never sends anything. Returns
404 when ``ENV`` is ``production``. Used by the ``/dev/emails`` page (Vite dev
builds only). Temporary: remove before shipping to production.
"""

from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, Depends

from app.auth.deps import current_user
from app.config import get_settings
from app.email.templates import inline_images, render_org_invite, render_password_reset
from app.errors import AppError

router = APIRouter(prefix="/dev/email-previews", tags=["dev"])

_PREVIEWS: dict[str, str] = {
    "password_reset": "Password reset",
    "org_invite": "Org member invite",
}


def _require_dev() -> None:
    if str(get_settings().ENV).lower() == "production":
        raise AppError("not_found", "Not found.", 404)


def _inline_for_browser(html: str) -> str:
    """Swap ``cid:`` image refs (resolved by mail clients) for data URLs."""
    for cid, png in inline_images().items():
        data_url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        html = html.replace(f'src="cid:{cid}"', f'src="{data_url}"')
    return html


def _build(preview_id: str) -> dict[str, str]:
    from app.routes.auth import _RESET_LINK_TTL, _reset_email_body  # noqa: PLC0415
    from app.routes.orgs import _invite_email_body  # noqa: PLC0415

    base = get_settings().FRONTEND_URL.rstrip("/")
    if preview_id == "password_reset":
        link = f"{base}/reset-password#token=preview-sample-token"
        minutes = int(_RESET_LINK_TTL.total_seconds() // 60)
        return {
            "subject": "Reset your Nubi password",
            "html": _inline_for_browser(render_password_reset(link, minutes=minutes)),
            "text": _reset_email_body(link),
        }
    # org_invite: long names on purpose, to show wrapping.
    link = f"{base}/invite/preview-sample-token"
    org_name = "Acme Analytics & Reporting International"
    role = "admin"
    inviter = "Jordan Example-Longname"
    return {
        "subject": f"You're invited to join {org_name} on Nubi",
        "html": _inline_for_browser(
            render_org_invite(link, org_name=org_name, role=role, inviter=inviter)
        ),
        "text": _invite_email_body(link, org_name=org_name, role=role, inviter=inviter),
    }


@router.get("")
async def list_previews(_user: dict[str, Any] = Depends(current_user)) -> list[dict[str, str]]:
    _require_dev()
    return [{"id": k, "label": v} for k, v in _PREVIEWS.items()]


@router.get("/{preview_id}")
async def get_preview(
    preview_id: str, _user: dict[str, Any] = Depends(current_user)
) -> dict[str, str]:
    _require_dev()
    if preview_id not in _PREVIEWS:
        raise AppError("not_found", "Unknown email preview.", 404)
    return _build(preview_id)
