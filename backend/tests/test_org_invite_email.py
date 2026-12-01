"""Org invites are emailed (purpose ``org_invite``) when outbound email is on,
and the admin can fetch the CURRENT link of a pending invite without rotating
it.

Route functions are called directly with ``fetchrow`` / ``_require_manage``
patched, like ``tests/security/test_sec_invites_and_linking.py``.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from tests.security import conftest_helpers  # noqa: F401  (env bootstrap)

ORG = str(uuid.uuid4())
NOW = datetime.now(timezone.utc)
MANAGER = {"id": str(uuid.uuid4()), "email": "boss@example.com", "name": "Boss"}


def _invite_row(**over):
    row = {
        "id": uuid.uuid4(), "email": "invitee@example.com", "role": "member",
        "status": "pending", "token": "will-be-replaced", "invited_by": MANAGER["id"],
        "created_at": NOW, "expires_at": NOW + timedelta(days=14),
    }
    row.update(over)
    return row


class _RecordingSender:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[dict] = []
        self.fail = fail

    def send(self, to, subject, body, attachment_name=None, attachment_data=None):
        if self.fail:
            raise OSError("smtp down")
        self.sent.append({"to": to, "subject": subject, "body": body})


async def _create(sender, *, existing_pending=False, role="member"):
    """Call create_invite; return (response, sender). Waits for the email task."""
    from app.routes import orgs

    calls = []

    async def fake_fetchrow(sql, *args):
        calls.append(sql)
        if "FROM org_members" in sql:
            return None  # not already a member
        if sql.startswith("SELECT id FROM org_invites"):
            return {"id": uuid.uuid4()} if existing_pending else None
        # INSERT/UPDATE ... RETURNING: echo the generated token back.
        token = args[3] if sql.startswith("INSERT") else args[2]
        return _invite_row(token=token, role=role)

    with (
        patch.object(orgs, "_require_manage", new=AsyncMock(return_value={"role": "owner"})),
        patch.object(orgs, "fetchrow", new=fake_fetchrow),
        patch.object(orgs, "_get_org_name", new=AsyncMock(return_value="Acme")),
        patch("app.jobs.report.get_default_sender", return_value=sender),
    ):
        out = await orgs.create_invite(
            ORG, orgs.CreateInviteIn(email="Invitee@Example.com", role=role), user=MANAGER
        )
        pending = list(orgs._invite_email_tasks)
        if pending:
            await asyncio.gather(*pending)
    return out, calls


@pytest.mark.asyncio
async def test_invite_is_emailed_with_frontend_url_link(caplog):
    from app.config import get_settings

    sender = _RecordingSender()
    with caplog.at_level(logging.INFO, logger="app.routes.orgs"):
        out, _ = await _create(sender)

    assert out.email_queued is True
    assert out.token
    assert len(sender.sent) == 1
    mail = sender.sent[0]
    assert mail["to"] == "invitee@example.com"
    assert "Acme" in mail["subject"]
    expected = f"{get_settings().FRONTEND_URL.rstrip('/')}/invite/{out.token}"
    assert expected in mail["body"]
    assert "Boss" in mail["body"]
    assert "email queued" in caplog.text


@pytest.mark.asyncio
async def test_reinvite_also_emails_the_new_link():
    sender = _RecordingSender()
    out, calls = await _create(sender, existing_pending=True, role="admin")
    assert any(c.startswith("UPDATE org_invites") for c in calls)
    assert out.email_queued is True
    assert len(sender.sent) == 1
    assert f"/invite/{out.token}" in sender.sent[0]["body"]


@pytest.mark.asyncio
async def test_no_transport_still_creates_invite_and_says_so(caplog):
    from app.jobs.report import NullSender

    with caplog.at_level(logging.INFO, logger="app.routes.orgs"):
        out, calls = await _create(NullSender())
    assert out.email_queued is False
    assert out.token  # the admin can still copy the link
    assert any(c.startswith("INSERT INTO org_invites") for c in calls)
    assert "email skipped" in caplog.text


@pytest.mark.asyncio
async def test_failed_send_does_not_fail_the_request(caplog):
    sender = _RecordingSender(fail=True)
    with caplog.at_level(logging.WARNING, logger="app.routes.orgs"):
        out, _ = await _create(sender)
    assert out.email_queued is True  # queued, not delivered
    assert out.token
    assert "email failed" in caplog.text


@pytest.mark.asyncio
async def test_email_queued_is_not_in_listings_or_link_responses():
    from app.routes import orgs

    assert "email_queued" not in orgs.InviteOut.model_fields
    assert "email_queued" not in orgs.InviteLinkOut.model_fields
    assert set(orgs.InviteLinkOut.model_fields) == {"token"}
