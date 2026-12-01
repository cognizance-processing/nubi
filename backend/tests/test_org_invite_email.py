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

    def send(
        self, to, subject, body, attachment_name=None, attachment_data=None, *,
        html=None, inline_images=None,
    ):
        if self.fail:
            raise OSError("smtp down")
        self.sent.append(
            {"to": to, "subject": subject, "body": body, "html": html, "inline_images": inline_images}
        )


async def _create(
    sender, *, existing_pending=False, existing_active=False, role="member",
    email="Invitee@Example.com", user=MANAGER, org_name="Acme", calls=None,
):
    """Call create_invite; return (response, sender). Waits for the email task.

    existing_pending: an EXPIRED pending invite exists (refreshed in place).
    existing_active: an UNEXPIRED pending invite exists (409 already_invited).
    """
    from app.routes import orgs

    calls = [] if calls is None else calls

    async def fake_fetchrow(sql, *args):
        calls.append(sql)
        if "FROM org_members" in sql:
            return None  # not already a member
        if sql.startswith("SELECT id, (expires_at > now()) AS active FROM org_invites"):
            if existing_active:
                return {"id": uuid.uuid4(), "active": True}
            return {"id": uuid.uuid4(), "active": False} if existing_pending else None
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
    assert f'href="{expected}"' in mail["html"]
    assert "Acme" in mail["html"]
    assert "as a member" in mail["body"]
    from app.email.templates import LOGO_CID
    assert f'src="cid:{LOGO_CID}"' in mail["html"]
    assert mail["inline_images"][LOGO_CID].startswith(b"\x89PNG")
    assert "email queued" in caplog.text


@pytest.mark.asyncio
async def test_reinviting_an_expired_invite_emails_the_new_link():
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

    lookup = next(c for c in calls if c.startswith("SELECT id, (expires_at > now()) AS active"))
    where = lookup.split("WHERE", 1)[1]
    assert "status = 'pending'" in where and "expires_at" not in where  # expired rows are found
    update = next(c for c in calls if c.startswith("UPDATE org_invites"))
    assert "token = $3" in update
    assert "expires_at = now() + INTERVAL '14 days'" in update
    assert not any(c.startswith("INSERT INTO org_invites") for c in calls)
    assert out.email_queued is True
    assert f"/invite/{out.token}" in sender.sent[0]["body"]


@pytest.mark.asyncio
async def test_create_invite_rejects_an_active_pending_invite():
    """Re-inviting an address with an unexpired invite would rotate its token
    and break the link already sent, so it is refused and nothing changes."""
    from app.errors import AppError

    sender = _RecordingSender()
    calls: list[str] = []
    with pytest.raises(AppError) as exc:
        await _create(sender, existing_active=True, role="admin", calls=calls)

    assert exc.value.status == 409
    assert exc.value.code == "already_invited"
    assert "Send email again" in exc.value.message
    assert not any(c.startswith(("UPDATE", "INSERT")) for c in calls)
    assert sender.sent == []


@pytest.mark.asyncio
async def test_create_invite_still_refuses_existing_members():
    from app.errors import AppError
    from app.routes import orgs

    async def fake_fetchrow(sql, *args):
        return {"?column?": 1} if "FROM org_members" in sql else None

    with (
        patch.object(orgs, "_require_manage", new=AsyncMock(return_value={"role": "owner"})),
        patch.object(orgs, "fetchrow", new=fake_fetchrow),
        pytest.raises(AppError) as exc,
    ):
        await orgs.create_invite(
            ORG, orgs.CreateInviteIn(email="member@example.com", role="member"), user=MANAGER
        )
    assert exc.value.status == 409 and exc.value.code == "already_member"


# ── Send email again (same token) ────────────────────────────────────────────


async def _send_again(sender, *, row="default", user=MANAGER):
    """Call send_invite_email for one pending invite; return (out, sqls, execute).
    *row* None simulates a missing / expired / revoked invite."""
    from app.routes import orgs

    invite = _invite_row(token="live-token") if row == "default" else row
    sqls = []

    async def fake_fetchrow(sql, *args):
        sqls.append(sql)
        return invite

    execute = AsyncMock()
    invite_id = str(invite["id"]) if invite else str(uuid.uuid4())
    with (
        patch.object(orgs, "_require_manage", new=AsyncMock(return_value={"role": "admin"})),
        patch.object(orgs, "fetchrow", new=fake_fetchrow),
        patch.object(orgs, "execute", new=execute),
        patch.object(orgs, "_get_org_name", new=AsyncMock(return_value="Acme")),
        patch("app.jobs.report.get_default_sender", return_value=sender),
    ):
        out = await orgs.send_invite_email(ORG, invite_id, user=user)
        pending = list(orgs._invite_email_tasks)
        if pending:
            await asyncio.gather(*pending)
    return out, sqls, execute


@pytest.mark.asyncio
async def test_send_again_emails_the_current_link_and_changes_nothing():
    from app.config import get_settings
    from app.routes import orgs

    sender = _RecordingSender()
    expires = NOW + timedelta(days=5)
    out, sqls, execute = await _send_again(
        sender, row=_invite_row(token="live-token", expires_at=expires)
    )

    assert out.email_queued is True and out.email_skipped is None
    assert set(orgs.InviteEmailOut.model_fields) == {"email_queued", "email_skipped"}
    assert len(sender.sent) == 1
    body = sender.sent[0]["body"]
    assert f"{get_settings().FRONTEND_URL.rstrip('/')}/invite/live-token" in body
    # The real expiry, not a fresh "14 days".
    exp = expires.astimezone(timezone.utc)
    assert f"before {exp.strftime('%B')} {exp.day}, {exp.year} (UTC)" in body
    assert "14 days" not in body
    # Read-only on the invite: one SELECT, no UPDATE / INSERT.
    assert len(sqls) == 1 and sqls[0].lstrip().upper().startswith("SELECT")
    assert "status = 'pending'" in sqls[0] and "expires_at > now()" in sqls[0]
    execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_again_for_expired_missing_or_revoked_invite_is_404():
    from app.errors import AppError

    sender = _RecordingSender()
    with pytest.raises(AppError) as exc:
        await _send_again(sender, row=None)
    assert exc.value.status == 404
    assert "Invite them again" in exc.value.message
    assert sender.sent == []


@pytest.mark.asyncio
async def test_send_again_rejects_a_malformed_invite_id_without_querying():
    from app.errors import AppError
    from app.routes import orgs

    fetchrow = AsyncMock()
    with (
        patch.object(orgs, "_require_manage", new=AsyncMock(return_value={"role": "owner"})),
        patch.object(orgs, "fetchrow", new=fetchrow),
        pytest.raises(AppError) as exc,
    ):
        await orgs.send_invite_email(ORG, "not-a-uuid", user=MANAGER)
    assert exc.value.status == 404
    fetchrow.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["member", "viewer"])
async def test_only_managers_can_send_an_invite_email_again(role):
    from app.errors import AppError
    from app.routes import orgs

    fetchrow = AsyncMock()
    with (
        patch.object(orgs, "_get_user_org_membership", new=AsyncMock(return_value={"role": role})),
        patch.object(orgs, "fetchrow", new=fetchrow),
        pytest.raises(AppError) as exc,
    ):
        await orgs.send_invite_email(ORG, str(uuid.uuid4()), user=MANAGER)
    assert exc.value.status == 403
    fetchrow.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_again_with_email_off_says_so():
    from app.jobs.report import NullSender

    out, _, execute = await _send_again(NullSender())
    assert out.email_queued is False and out.email_skipped == "off"
    execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_again_within_cooldown_is_skipped_without_rotating(limits):
    sender = _RecordingSender()
    row = _invite_row(token="live-token")
    first, _, _ = await _send_again(sender, row=row)
    second, sqls, execute = await _send_again(sender, row=row)

    assert first.email_queued is True
    assert second.email_queued is False and second.email_skipped == "cooldown"
    assert len(sender.sent) == 1
    assert all(s.lstrip().upper().startswith("SELECT") for s in sqls)
    execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_again_counts_towards_the_inviter_cap(limits):
    limits.setenv("NUBI_RATELIMIT_INVITE_EMAILS_PER_INVITER_HOUR", "1")
    sender = _RecordingSender()
    first, _, _ = await _send_again(sender, row=_invite_row(email="a@example.com"))
    second, _, execute = await _send_again(sender, row=_invite_row(email="b@example.com"))

    assert first.email_queued is True
    assert second.email_skipped == "limit"
    assert len(sender.sent) == 1
    execute.assert_not_awaited()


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
async def test_plain_and_html_parts_show_the_same_inviter_and_expiry():
    from html import escape

    from app.routes import orgs

    sender = _RecordingSender()
    inviter = "Evil\r\nName " + "A" * 120  # over the 80-char display cap
    with patch.object(orgs, "_get_org_name", new=AsyncMock(return_value="Acme")):
        await orgs._send_org_invite(
            sender, invite_id="i1", org_id=ORG, to="invitee@example.com", token="tok",
            role="admin", inviter=inviter, expires_at="2027-03-03T12:00:00+00:00",
        )
    mail = sender.sent[0]
    who = orgs._email_display(inviter)
    assert len(who) == 80 and who.startswith("Evil Name A")
    assert mail["body"].startswith(f"{who} invited you")
    assert f"{escape(who)} invited you" in mail["html"]
    assert "A" * 120 not in mail["html"] and "\r" not in mail["html"]
    when = "before March 3, 2027 (UTC)"
    assert f"open this link {when}" in mail["body"]
    assert f"open this link {when}" in mail["html"]
    assert "as an admin" in mail["body"] and "as an admin" in mail["html"]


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
async def test_new_invites_to_one_address_in_a_burst_send_one_email(limits, caplog):
    """E.g. invite, revoke, invite again within the cooldown: every invite is
    created with its own link, but only the first is emailed."""
    sender = _RecordingSender()
    with caplog.at_level(logging.INFO, logger="app.routes.orgs"):
        outs = [await _create(sender) for _ in range(3)]

    assert len(sender.sent) == 1
    assert [o.email_queued for o, _ in outs] == [True, False, False]
    assert [o.email_skipped for o, _ in outs] == [None, "cooldown", "cooldown"]
    assert len({o.token for o, _ in outs}) == 3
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
