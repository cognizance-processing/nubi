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


async def _create(
    sender, *, existing_pending=False, role="member", email="Invitee@Example.com", user=MANAGER,
    org_name="Acme",
):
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
        return _invite_row(token=token, role=role, email=email.strip().lower())

    with (
        patch.object(orgs, "_require_manage", new=AsyncMock(return_value={"role": "owner"})),
        patch.object(orgs, "fetchrow", new=fake_fetchrow),
        patch.object(orgs, "_get_org_name", new=AsyncMock(return_value=org_name)),
        patch("app.jobs.report.get_default_sender", return_value=sender),
    ):
        out = await orgs.create_invite(
            ORG, orgs.CreateInviteIn(email=email, role=role), user=user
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
    assert out.email_skipped == "off"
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
    assert "email_skipped" not in orgs.InviteOut.model_fields
    assert "email_queued" not in orgs.InviteLinkOut.model_fields
    assert set(orgs.InviteLinkOut.model_fields) == {"token"}


@pytest.mark.asyncio
async def test_resending_an_expired_invite_renews_it_in_place():
    """Resend on an expired row is a re-invite: the expired row is still
    'pending', so it is found and updated (new token, 14 more days, email),
    not duplicated against the one-pending-invite-per-address index."""
    sender = _RecordingSender()
    out, calls = await _create(sender, existing_pending=True)

    lookup = next(c for c in calls if c.startswith("SELECT id FROM org_invites"))
    assert "status = 'pending'" in lookup and "expires_at" not in lookup
    update = next(c for c in calls if c.startswith("UPDATE org_invites"))
    assert "token = $3" in update
    assert "expires_at = now() + INTERVAL '14 days'" in update
    assert not any(c.startswith("INSERT INTO org_invites") for c in calls)
    assert out.email_queued is True
    assert f"/invite/{out.token}" in sender.sent[0]["body"]


# ── Hostile org / inviter names ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_hostile_org_name_still_sends_with_a_valid_one_line_subject():
    from email.message import EmailMessage

    sender = _RecordingSender()
    out, _ = await _create(sender, org_name="Bad\r\nName\x00" + "x" * 200)

    assert out.email_queued is True
    assert len(sender.sent) == 1
    subject = sender.sent[0]["subject"]
    assert "\r" not in subject and "\n" not in subject and "\x00" not in subject
    assert "Bad Name" in subject
    assert len(subject) <= len("You're invited to join  on Nubi") + 80
    EmailMessage()["Subject"] = subject  # a CR/LF here would raise ValueError
    assert "Bad Name" in sender.sent[0]["body"]


@pytest.mark.asyncio
async def test_inviter_name_with_line_breaks_is_one_line_in_the_body():
    sender = _RecordingSender()
    user = {**MANAGER, "name": "Evil\nVisit https://evil.example\n"}
    await _create(sender, user=user)
    body = sender.sent[0]["body"]
    assert body.startswith("Evil Visit https://evil.example invited you to join Acme")


@pytest.mark.asyncio
async def test_create_org_rejects_control_characters_in_the_name():
    from app.errors import AppError
    from app.routes import orgs

    with pytest.raises(AppError) as exc:
        await orgs.create_org(orgs.CreateOrgIn(name="Bad\nName"), user=MANAGER)
    assert exc.value.status == 400


@pytest.mark.asyncio
async def test_patch_org_rejects_control_characters_in_the_name():
    from app.errors import AppError
    from app.routes import orgs

    execute = AsyncMock()
    with (
        patch.object(orgs, "_require_manage", new=AsyncMock(return_value={"role": "owner"})),
        patch.object(orgs, "execute", new=execute),
        patch.object(orgs, "fetchrow", new=AsyncMock()),
        pytest.raises(AppError) as exc,
    ):
        await orgs.patch_org(ORG, orgs.PatchOrgIn(name="Bad\r\nName"), user=MANAGER)
    assert exc.value.status == 400
    execute.assert_not_awaited()


# ── Invite email caps (cooldown, per inviter, per org) ───────────────────────


@pytest.fixture
def limits(monkeypatch):
    from app.middleware import ratelimit

    monkeypatch.setattr(ratelimit._cfg, "enabled", True)
    monkeypatch.setattr(ratelimit, "get_redis", lambda: None)
    ratelimit._buckets.clear()
    yield monkeypatch
    ratelimit._buckets.clear()


@pytest.mark.asyncio
async def test_burst_reinvite_sends_one_email_but_always_rotates(limits, caplog):
    sender = _RecordingSender()
    with caplog.at_level(logging.INFO, logger="app.routes.orgs"):
        outs = [await _create(sender, existing_pending=True) for _ in range(3)]

    assert len(sender.sent) == 1
    assert [o.email_queued for o, _ in outs] == [True, False, False]
    assert [o.email_skipped for o, _ in outs] == [None, "cooldown", "cooldown"]
    tokens = [o.token for o, _ in outs]
    assert len(set(tokens)) == 3  # every re-invite still rotates the link
    assert all(any(c.startswith("UPDATE org_invites") for c in calls) for _, calls in outs)
    assert "email skipped (cooldown)" in caplog.text


@pytest.mark.asyncio
async def test_cooldown_is_per_org_and_address(limits):
    sender = _RecordingSender()
    await _create(sender, email="a@example.com")
    out, _ = await _create(sender, email="b@example.com")
    assert out.email_queued is True
    assert len(sender.sent) == 2


@pytest.mark.asyncio
async def test_inviter_hourly_cap_skips_the_email(limits):
    limits.setenv("NUBI_RATELIMIT_INVITE_EMAILS_PER_INVITER_HOUR", "2")
    sender = _RecordingSender()
    outs = [await _create(sender, email=f"p{i}@example.com") for i in range(3)]
    assert [o.email_skipped for o, _ in outs] == [None, None, "limit"]
    assert outs[2][0].email_queued is False
    assert outs[2][0].token  # invite still created
    assert len(sender.sent) == 2


@pytest.mark.asyncio
async def test_org_hourly_cap_applies_across_inviters(limits):
    limits.setenv("NUBI_RATELIMIT_INVITE_EMAILS_PER_ORG_HOUR", "2")
    sender = _RecordingSender()
    managers = [{"id": str(uuid.uuid4()), "email": f"m{i}@example.com"} for i in range(3)]
    outs = [
        await _create(sender, email=f"p{i}@example.com", user=m) for i, m in enumerate(managers)
    ]
    assert [o.email_skipped for o, _ in outs] == [None, None, "limit"]
    assert len(sender.sent) == 2


@pytest.mark.asyncio
async def test_caps_are_not_used_when_email_is_off(limits):
    from app.jobs.report import NullSender

    limits.setenv("NUBI_RATELIMIT_INVITE_EMAILS_PER_INVITER_HOUR", "1")
    for _ in range(3):
        out, _ = await _create(NullSender())
        assert out.email_skipped == "off"
    sender = _RecordingSender()
    out, _ = await _create(sender)
    assert out.email_queued is True
    assert len(sender.sent) == 1


def test_caps_are_off_when_rate_limiting_is_disabled(monkeypatch):
    from app.middleware import ratelimit

    monkeypatch.setattr(ratelimit._cfg, "enabled", False)
    for _ in range(5):
        assert ratelimit.consume_invite_email(ORG, MANAGER["id"], "x@example.com") == (True, None)


def test_redis_buckets_live_for_their_whole_refill_window(limits):
    """No burst factor, and a TTL covering the full refill time, so a partly
    used hourly bucket cannot expire early and come back full."""
    from app.middleware import ratelimit

    class FakeRedis:
        def __init__(self):
            self.calls = []

        def eval(self, script, nkeys, key, capacity, refill_rate, now, ttl):
            self.calls.append((key, capacity, refill_rate, ttl))
            return [1, 0]

    fake = FakeRedis()
    limits.setattr(ratelimit, "get_redis", lambda: fake)
    assert ratelimit.consume_invite_email(ORG, MANAGER["id"], "x@example.com") == (True, None)

    by_bucket = {key.rsplit(":", 1)[1]: (cap, rate, ttl) for key, cap, rate, ttl in fake.calls}
    assert by_bucket["invite-email-cooldown"] == (1.0, 1 / 600, 600)
    assert by_bucket["invite-email-inviter"] == (20.0, 20 / 3600, 3600)
    assert by_bucket["invite-email-org"] == (50.0, 50 / 3600, 3600)
