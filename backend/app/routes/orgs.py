"""Org management endpoints — all endpoints under /orgs.

Endpoints
---------
GET    /orgs              — list the orgs the current user belongs to.
GET    /orgs/{id}         — fetch a single org the user is a member of (404 otherwise).
POST   /orgs              — create a new org with the current user as owner.
PATCH  /orgs/{id}         — rename an org and/or set its avatar_url.
GET    /orgs/{id}/deletion-impact — describe what would be deleted (can_delete, blockers, deletes).
DELETE /orgs/{id}         — delete an org and its projects (requires confirm_name).

Authentication
--------------
Every endpoint requires a valid first-party Bearer token (``current_user``
dependency).  A user can only see/access orgs they are a member of.

Response shape for GET /orgs
-----------------------------
::

    {
        "orgs": [
            {"id": "<uuid>", "name": "<str>", "role": "<str>"},
            ...
        ]
    }

The list always contains at least the user's personal org (created at
registration via ``_create_personal_org``).

This module attaches itself to the shared ``api_router`` at import time so
that ``main.py``'s ``include_router(api_router, prefix="/api/v1")`` picks it
up automatically.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.auth.deps import current_user
from app.auth.roles import get_org_role
from app.db import execute, fetch, fetchrow
from app.errors import AppError
from app.repos import projects as projects_repo
from app.repos.provider import Repo, get_repo
from app.routes import api_router
from app.routes._org import forget_membership

logger = logging.getLogger(__name__)

# ── Sub-router ────────────────────────────────────────────────────────────────
async def _enforce_org_pin(request: Request) -> None:
    """A credential issued for one org (API key, OAuth token, host-mode embed)
    may only use these routes for THAT org.

    Runs after authentication for every route on this router. Org-specific
    routes must name the pinned org; routes with no org in the path (create an
    org, accept an invite) are not available to a pinned credential at all.
    The org listing is narrowed in its handler.
    """
    from app.routes._org import api_key_org_pin, host_mode_org_pin  # noqa: PLC0415

    pinned = api_key_org_pin.get() or host_mode_org_pin.get()
    if not pinned:
        return
    path_org = request.path_params.get("org_id")
    if path_org is not None:
        if str(path_org) != str(pinned):
            raise AppError(
                "forbidden", "This credential is scoped to a different organisation.", 403
            )
        return
    if request.method != "GET":
        raise AppError(
            "forbidden", "This credential cannot manage organisations.", 403
        )


async def _pinned_user(
    request: Request, user: dict[str, Any] = Depends(current_user)
) -> None:
    # Depends on current_user so the pin is set before it is checked.
    await _enforce_org_pin(request)


router = APIRouter(prefix="/orgs", tags=["orgs"], dependencies=[Depends(_pinned_user)])


# ── Pydantic response schemas ─────────────────────────────────────────────────

class OrgOut(BaseModel):
    """A single org membership entry."""

    id: str
    name: str
    role: str
    avatar_url: str | None = None


class OrgsListResponse(BaseModel):
    """Response body for GET /orgs."""

    orgs: list[OrgOut]


class OrgDetailResponse(BaseModel):
    """Response body for GET /orgs/{id}."""

    id: str
    name: str
    role: str
    avatar_url: str | None = None


class ImpactBlocker(BaseModel):
    """A blocker that prevents deletion."""

    type: str
    count: int
    reason: str


class ImpactDelete(BaseModel):
    """A resource category that would be deleted."""

    type: str
    count: int


class DeletionImpactResponse(BaseModel):
    """Response body for GET /orgs/{id}/deletion-impact."""

    can_delete: bool
    blockers: list[ImpactBlocker]
    deletes: list[ImpactDelete]
    name: str


# ── Request schemas ───────────────────────────────────────────────────────────

class CreateOrgIn(BaseModel):
    """Request body for POST /orgs."""

    name: str


class PatchOrgIn(BaseModel):
    """Request body for PATCH /orgs/{id}."""

    name: str | None = None
    avatar_url: str | None = None


class DeleteOrgIn(BaseModel):
    """Request body for DELETE /orgs/{id}."""

    confirm_name: str


# ── Members & invites ─────────────────────────────────────────────────────────

# The org role set. `owner` has full control (incl. deleting the org); `admin`
# can manage members + settings; `member` uses the workspace; `viewer` is
# intended read-only (enforcement is a future concern — see routes docstring).
VALID_ROLES = ("owner", "admin", "member", "viewer")
MANAGE_ROLES = ("owner", "admin")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Control characters (incl. CR/LF) and Unicode line/paragraph separators.
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f  ]")


def _reject_control_chars(name: str) -> None:
    """Org names are shown in email subjects and headers: no line breaks or
    other control characters."""
    if _CONTROL_RE.search(name or ""):
        raise AppError(
            "invalid_request", "Org name cannot contain line breaks or control characters.", 400
        )


def _email_display(value: Any, limit: int = 80) -> str:
    """One-line, length-capped text for an email subject/body. Control
    characters become spaces (a CR/LF would make the Subject header invalid),
    whitespace runs collapse, and anything over *limit* is cut with '...'."""
    text = " ".join(_CONTROL_RE.sub(" ", str(value or "")).split())
    if len(text) > limit:
        text = text[: limit - 3].rstrip() + "..."
    return text


class MemberOut(BaseModel):
    user_id: str
    name: str | None = None
    email: str
    role: str


class MembersListResponse(BaseModel):
    members: list[MemberOut]


class UpdateMemberRoleIn(BaseModel):
    role: str


class InviteOut(BaseModel):
    id: str
    email: str
    role: str
    status: str
    # The secret link token. Returned ONCE, to the person who creates (or
    # re-sends) the invite; listings never include it.
    token: str | None = None
    invited_by: str | None = None
    created_at: str
    expires_at: str


class CreatedInviteOut(InviteOut):
    # True when the invite email was queued with a real mail transport. It
    # does NOT mean the email was delivered (sending happens after the
    # response; failures are only logged). False when outbound email is off
    # for invites (no SMTP_HOST, or EMAIL_ALLOWED_PURPOSES leaves out
    # org_invite) — the admin has to share the link themselves.
    email_queued: bool = False
    # Why no email was queued (None when one was): "off" (outbound email is
    # off for invites), "cooldown" (this address was emailed a few minutes
    # ago) or "limit" (the inviter's or org's hourly invite email cap).
    email_skipped: Literal["off", "cooldown", "limit"] | None = None


class InviteLinkOut(BaseModel):
    token: str


class InviteEmailOut(BaseModel):
    """Result of sending a pending invite's email again (no token: it is
    unchanged, and GET .../link returns it)."""

    email_queued: bool = False
    email_skipped: Literal["off", "cooldown", "limit"] | None = None


class InvitesListResponse(BaseModel):
    invites: list[InviteOut]


class CreateInviteIn(BaseModel):
    email: str
    role: str = "member"


class InvitePreview(BaseModel):
    org_id: str
    org_name: str
    role: str
    email: str
    status: str


# ── DB helpers ────────────────────────────────────────────────────────────────

async def _list_user_orgs(user_id: str) -> list[dict[str, Any]]:
    """Return all orgs the user is a member of, with their role.

    Joins ``org_members`` and ``orgs`` for the given *user_id*.

    Parameters
    ----------
    user_id:
        UUID string of the authenticated user.

    Returns
    -------
    list[dict]
        Each entry has ``id``, ``name``, ``role`` and ``avatar_url``.
    """
    rows = await fetch(
        """
        SELECT o.id, o.name, om.role, o.avatar_url
        FROM org_members om
        JOIN orgs o ON o.id = om.org_id
        WHERE om.user_id = $1::uuid
        ORDER BY o.name
        """,
        user_id,
    )
    return [
        {"id": str(r["id"]), "name": r["name"], "role": r["role"], "avatar_url": r.get("avatar_url")}
        for r in rows
    ]


async def _get_user_org_membership(user_id: str, org_id: str) -> dict[str, Any] | None:
    """Return the org + role if the user is a member, else None.

    Parameters
    ----------
    user_id:
        UUID string of the authenticated user.
    org_id:
        UUID string of the org to look up.

    Returns
    -------
    dict or None
        ``{id, name, role, avatar_url}`` if the user is a member; ``None`` otherwise.
    """
    row = await fetchrow(
        """
        SELECT o.id, o.name, om.role, o.avatar_url
        FROM org_members om
        JOIN orgs o ON o.id = om.org_id
        WHERE om.user_id = $1::uuid
          AND om.org_id  = $2::uuid
        """,
        user_id,
        org_id,
    )
    if row is None:
        return None
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "role": row["role"],
        "avatar_url": row.get("avatar_url"),
    }


async def _get_org_name(org_id: str) -> str | None:
    """Return the raw org name, or None if not found.

    Parameters
    ----------
    org_id:
        UUID string of the org.

    Returns
    -------
    str or None
        The org name, or ``None`` if the org doesn't exist.
    """
    row = await fetchrow(
        "SELECT name FROM orgs WHERE id = $1::uuid",
        org_id,
    )
    if row is None:
        return None
    return str(row["name"])


async def _require_manage(user_id: str, org_id: str) -> dict[str, Any]:
    """Return the caller's membership if they can manage members (owner/admin).

    Raises 404 if not a member (no info leak), 403 if a member but not a manager.
    """
    membership = await _get_user_org_membership(user_id, org_id)
    if membership is None:
        raise AppError("not_found", "Org not found.", 404)
    if membership["role"] not in MANAGE_ROLES:
        raise AppError("forbidden", "Only owners and admins can manage members.", 403)
    return membership


async def _count_owners(org_id: str) -> int:
    """Return the number of owners in an org (for the last-owner guard)."""
    row = await fetchrow(
        "SELECT count(*)::int AS n FROM org_members WHERE org_id = $1::uuid AND role = 'owner'",
        org_id,
    )
    return int(row["n"]) if row else 0


async def _count_org_resource(table: str, org_id: str) -> int:
    """Return the row count for *table* scoped to *org_id*.

    Only tables in the known allowlist are queried; unknown tables return 0.

    Parameters
    ----------
    table:
        One of the allowed table names (datastores, boards, queries, widgets,
        flows, secrets).
    org_id:
        UUID string of the org.

    Returns
    -------
    int
        Row count; 0 on unknown table or DB error.
    """
    _ALLOWED_TABLES = frozenset(
        {"datastores", "boards", "queries", "widgets", "flows", "secrets"}
    )
    if table not in _ALLOWED_TABLES:
        return 0
    row = await fetchrow(
        f"SELECT count(*)::int AS n FROM {table} WHERE org_id = $1::uuid",  # noqa: S608
        org_id,
    )
    if row is None:
        return 0
    return int(row["n"])


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("", response_model=OrgsListResponse)
async def list_orgs(
    user: dict[str, Any] = Depends(current_user),
) -> OrgsListResponse:
    """List all orgs the current user belongs to.

    Always returns at least the user's personal org (created at registration).

    Returns
    -------
    200 {orgs: [{id, name, role}, ...]}
    """
    user_id = str(user["id"])
    orgs = await _list_user_orgs(user_id)
    # A credential pinned to one org sees only that org.
    from app.routes._org import api_key_org_pin, host_mode_org_pin  # noqa: PLC0415

    pinned = api_key_org_pin.get() or host_mode_org_pin.get()
    if pinned:
        orgs = [o for o in orgs if str(o["id"]) == str(pinned)]
    return OrgsListResponse(orgs=[OrgOut(**o) for o in orgs])


@router.get("/{org_id}/deletion-impact", response_model=DeletionImpactResponse)
async def get_org_deletion_impact(
    org_id: str,
    user: dict[str, Any] = Depends(current_user),
) -> DeletionImpactResponse:
    """Return a summary of what deleting this org would affect.

    Deleting an org also deletes its projects and their resources, so projects
    are reported under ``deletes`` (not as a blocker) and ``can_delete`` is
    true for any org the caller can see.

    Parameters
    ----------
    org_id:
        UUID of the org to inspect.

    Returns
    -------
    200 {can_delete, blockers, deletes, name}

    Raises
    ------
    AppError("not_found", 404)
        If the org doesn't exist or the user isn't a member.
    """
    user_id = str(user["id"])
    org = await _get_user_org_membership(user_id, org_id)
    if org is None:
        raise AppError("not_found", "Org not found.", 404)

    org_name = org["name"]
    blockers: list[ImpactBlocker] = []
    deletes: list[ImpactDelete] = []

    # Projects (and everything inside them) are deleted with the org — the DB
    # cascades from orgs → projects → project resources. Project deletion's
    # "last project" rule only applies to a standalone project delete.
    project_count = await projects_repo.count_projects(org_id)
    if project_count > 0:
        deletes.append(ImpactDelete(type="projects", count=project_count))

    for resource_type, table in [
        ("datastores", "datastores"),
        ("boards", "boards"),
        ("queries", "queries"),
        ("widgets", "widgets"),
        ("flows", "flows"),
        ("secrets", "secrets"),
    ]:
        count = await _count_org_resource(table, org_id)
        if count > 0:
            deletes.append(ImpactDelete(type=resource_type, count=count))

    can_delete = len(blockers) == 0
    return DeletionImpactResponse(
        can_delete=can_delete,
        blockers=blockers,
        deletes=deletes,
        name=org_name,
    )


@router.get("/{org_id}", response_model=OrgDetailResponse)
async def get_org(
    org_id: str,
    user: dict[str, Any] = Depends(current_user),
) -> OrgDetailResponse:
    """Fetch a single org the current user is a member of.

    Returns 404 if the org does not exist OR the user is not a member —
    no cross-org information leaks.

    Parameters
    ----------
    org_id:
        UUID of the org to fetch.

    Returns
    -------
    200 {id, name, role}

    Raises
    ------
    AppError("not_found", 404)
        If the org doesn't exist or the user isn't a member.
    """
    user_id = str(user["id"])
    org = await _get_user_org_membership(user_id, org_id)
    if org is None:
        raise AppError("not_found", "Org not found.", 404)
    return OrgDetailResponse(**org)


@router.post("", response_model=OrgDetailResponse, status_code=201)
async def create_org(
    body: CreateOrgIn,
    user: dict[str, Any] = Depends(current_user),
) -> OrgDetailResponse:
    """Create a new org with the current user as owner.

    Parameters
    ----------
    body.name:
        Human-readable name for the new org.

    Returns
    -------
    201 {id, name, role}
    """
    _reject_control_chars(body.name)
    user_id = str(user["id"])
    org_id = str(uuid.uuid4())

    # Clean-first immutable slug from the org name; suffixed only on collision
    # (see app.onboarding.insert_org_with_unique_slug).
    from app.onboarding import insert_org_with_unique_slug  # noqa: PLC0415

    await insert_org_with_unique_slug(org_id, body.name, body.name)
    await execute(
        """
        INSERT INTO org_members (org_id, user_id, role)
        VALUES ($1, $2, 'owner')
        """,
        org_id,
        user_id,
    )

    # Every org gets a frictionless default project from the moment it exists.
    # The project starts EMPTY — demo content is seeded into THIS project only
    # when the user opts in (the onboarding "add demo data" path via
    # POST /projects/sample/restore).
    await projects_repo.create_project(
        org_id=org_id,
        name="Default",
        created_by=user_id,
    )

    return OrgDetailResponse(id=org_id, name=body.name, role="owner")


@router.patch("/{org_id}", response_model=OrgDetailResponse)
async def patch_org(
    org_id: str,
    body: PatchOrgIn,
    user: dict[str, Any] = Depends(current_user),
) -> OrgDetailResponse:
    """Rename an org and/or set its avatar_url.

    At least one of ``name`` or ``avatar_url`` must be provided. The caller
    must be a member of the org.

    Parameters
    ----------
    org_id:
        UUID of the org to update.
    body.name:
        New human-readable name for the org (optional).
    body.avatar_url:
        New avatar URL for the org (optional). An explicit ``null`` or empty
        string clears it; omitting the field leaves it unchanged.

    Returns
    -------
    200 {id, name, role}

    Raises
    ------
    AppError("not_found", 404)
        If the org doesn't exist or the user isn't a member.
    AppError("invalid_request", 400)
        If neither ``name`` nor ``avatar_url`` is provided.
    """
    user_id = str(user["id"])
    org = await _require_manage(user_id, org_id)  # owner/admin only (also blocks viewer/member)

    # ``avatar_url`` distinguishes "omitted" (leave as-is) from an explicit
    # ``null``/``""`` (clear it), so test field presence, not the value.
    avatar_set = "avatar_url" in body.model_fields_set
    if body.name is None and not avatar_set:
        raise AppError("invalid_request", "At least one of name or avatar_url must be provided.", 400)

    updates: list[str] = []
    values: list[Any] = []
    idx = 1

    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise AppError("invalid_request", "Org name cannot be empty.", 400)
        _reject_control_chars(name)
        updates.append(f"name = ${idx}")
        values.append(name)
        idx += 1

    avatar_url = org.get("avatar_url")
    if avatar_set:
        avatar_url = (body.avatar_url or "").strip() or None
        updates.append(f"avatar_url = ${idx}")
        values.append(avatar_url)
        idx += 1

    # NOTE: the `orgs` table has no `updated_at` column (see 0005/0019), so we
    # do not set it here — doing so raised UndefinedColumnError (500) on rename.
    set_clause = ", ".join(updates)
    values.append(org_id)

    await execute(
        f"UPDATE orgs SET {set_clause} WHERE id = ${idx}::uuid",  # noqa: S608
        *values,
    )

    # Return the updated org detail; re-resolve name from DB in case it changed.
    updated_name = body.name.strip() if body.name is not None else org["name"]
    return OrgDetailResponse(
        id=org_id, name=updated_name, role=org["role"], avatar_url=avatar_url,
    )


@router.delete("/{org_id}", status_code=204)
async def delete_org(
    org_id: str,
    body: DeleteOrgIn,
    user: dict[str, Any] = Depends(current_user),
) -> None:
    """Delete an org.

    Rules
    -----
    1.  The caller must be a member of the org.
    2.  The caller must supply ``confirm_name`` matching the org's exact name
        (case-sensitive). Mismatch → 422.
    3.  On success the org's projects and all org-scoped data are
        cascade-deleted by the DB (foreign key ``ON DELETE CASCADE``), matching
        what GET /orgs/{id}/deletion-impact lists under ``deletes``.

    Parameters
    ----------
    org_id:
        UUID of the org to delete.
    body.confirm_name:
        Must exactly equal the org's current name.

    Returns
    -------
    204 No Content

    Raises
    ------
    AppError("not_found", 404)
        If the org doesn't exist or the user isn't a member.
    AppError("confirm_name_mismatch", 422)
        If ``confirm_name`` does not match the org's name exactly.
    """
    user_id = str(user["id"])
    org = await _require_manage(user_id, org_id)  # owner/admin only (also blocks viewer/member)

    # Rule 2: confirm_name must match.
    if body.confirm_name != org["name"]:
        raise AppError(
            "confirm_name_mismatch",
            (
                f"The confirmation name '{body.confirm_name}' does not match "
                f"the org name '{org['name']}'. Please type the exact org name to confirm deletion."
            ),
            422,
        )

    # One statement, so it is atomic: the DB cascades (FK ON DELETE CASCADE) to
    # org_members, projects and every org/project-scoped resource table — the
    # same set GET /deletion-impact reports.
    await execute(
        "DELETE FROM orgs WHERE id = $1::uuid",
        org_id,
    )
    forget_membership(org_id=org_id)


# ── Members ───────────────────────────────────────────────────────────────────

@router.get("/{org_id}/members", response_model=MembersListResponse)
async def list_members(
    org_id: str,
    user: dict[str, Any] = Depends(current_user),
) -> MembersListResponse:
    """List the members of an org (any member may view). 404 if not a member."""
    membership = await _get_user_org_membership(str(user["id"]), org_id)
    if membership is None:
        raise AppError("not_found", "Org not found.", 404)
    rows = await fetch(
        """
        SELECT u.id AS user_id, u.name, u.email, om.role
        FROM org_members om
        JOIN users u ON u.id = om.user_id
        WHERE om.org_id = $1::uuid
        ORDER BY
            CASE om.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 WHEN 'member' THEN 2 ELSE 3 END,
            lower(u.email)
        """,
        org_id,
    )
    return MembersListResponse(members=[
        MemberOut(user_id=str(r["user_id"]), name=r["name"], email=str(r["email"]), role=r["role"])
        for r in rows
    ])


@router.put("/{org_id}/members/{member_id}", response_model=MemberOut)
async def update_member_role(
    org_id: str,
    member_id: str,
    body: UpdateMemberRoleIn,
    user: dict[str, Any] = Depends(current_user),
) -> MemberOut:
    """Change a member's role (owner/admin only). Owners are required to grant or
    revoke the `owner` role, and the last owner cannot be demoted."""
    manager = await _require_manage(str(user["id"]), org_id)
    if body.role not in VALID_ROLES:
        raise AppError("invalid_request", f"Role must be one of {VALID_ROLES}.", 400)

    target = await fetchrow(
        "SELECT om.role, u.name, u.email FROM org_members om JOIN users u ON u.id = om.user_id "
        "WHERE om.org_id = $1::uuid AND om.user_id = $2::uuid",
        org_id, member_id,
    )
    if target is None:
        raise AppError("not_found", "Member not found.", 404)

    if (body.role == "owner" or target["role"] == "owner") and manager["role"] != "owner":
        raise AppError("forbidden", "Only an owner can grant or revoke the owner role.", 403)
    if target["role"] == "owner" and body.role != "owner" and await _count_owners(org_id) <= 1:
        raise AppError("invalid_request", "Cannot demote the last owner of the org.", 400)

    await execute(
        "UPDATE org_members SET role = $3 WHERE org_id = $1::uuid AND user_id = $2::uuid",
        org_id, member_id, body.role,
    )
    forget_membership(member_id, org_id)
    if body.role not in ("owner", "admin"):
        # No longer allowed to manage bridges: the tokens they minted go too.
        await _revoke_member_bridge_tokens(member_id, org_id)
    return MemberOut(user_id=member_id, name=target["name"], email=str(target["email"]), role=body.role)


@router.delete("/{org_id}/members/{member_id}", status_code=204)
async def remove_member(
    org_id: str,
    member_id: str,
    user: dict[str, Any] = Depends(current_user),
    repo: Repo = Depends(get_repo),
) -> None:
    """Remove a member (owner/admin only). Only an owner can remove an owner, and
    the last owner cannot be removed."""
    manager = await _require_manage(str(user["id"]), org_id)
    # Use the canonical get_org_role helper instead of an inline fetchrow.
    target_role = await get_org_role(member_id, org_id, repo)
    if target_role is None:
        raise AppError("not_found", "Member not found.", 404)
    if target_role == "owner" and manager["role"] != "owner":
        raise AppError("forbidden", "Only an owner can remove an owner.", 403)
    if target_role == "owner" and await _count_owners(org_id) <= 1:
        raise AppError("invalid_request", "Cannot remove the last owner of the org.", 400)
    await execute(
        "DELETE FROM org_members WHERE org_id = $1::uuid AND user_id = $2::uuid",
        org_id, member_id,
    )
    forget_membership(member_id, org_id)
    await _revoke_member_credentials(member_id, org_id)


async def _revoke_member_credentials(user_id: str, org_id: str) -> None:
    """Revoke the org-scoped credentials of someone who has left the org:
    their API keys and their connected-app (OAuth) grants. Best-effort per
    store — the membership row is already gone, which on its own stops both
    from authenticating."""
    try:
        from app.auth.api_keys import get_api_key_store  # noqa: PLC0415

        await get_api_key_store().revoke_all_for_user(user_id, org_id)
    except Exception:  # noqa: BLE001
        pass
    try:
        from app.auth.oauth import get_oauth_store  # noqa: PLC0415

        store = get_oauth_store()
        for grant in await store.list_grants(user_id, org_id):
            await store.revoke_grant(str(grant["id"]), user_id, org_id)
    except Exception:  # noqa: BLE001
        pass
    await _revoke_member_bridge_tokens(user_id, org_id)


async def _revoke_member_bridge_tokens(user_id: str, org_id: str) -> None:
    """Revoke the bridge tokens *user_id* created in *org_id* and drop the
    tunnels that were using them.  A bridge token is a credential its creator
    holds outside the app, so it goes when they leave the org or lose the role
    that lets them manage bridges."""
    try:
        from app.auth.bridge_tokens import get_bridge_token_store  # noqa: PLC0415

        bridge_ids = await get_bridge_token_store().revoke_all_for_user(user_id, org_id)
    except Exception:  # noqa: BLE001
        return
    for bridge_id in bridge_ids:
        try:
            from app.bridges.broker import get_broker  # noqa: PLC0415

            # The agent may have been using another, still-valid token; if so
            # it simply reconnects.  One that held a revoked token cannot.
            await get_broker().drop(bridge_id)
        except Exception:  # noqa: BLE001
            pass


# ── Invites ─────────────────────────────────────────────────────────────────--

def _invite_row_to_out(r: dict[str, Any], *, with_token: bool = False) -> InviteOut:
    return InviteOut(
        id=str(r["id"]),
        email=str(r["email"]),
        role=r["role"],
        status=r["status"],
        token=r["token"] if with_token else None,
        invited_by=str(r["invited_by"]) if r["invited_by"] else None,
        created_at=r["created_at"].isoformat(),
        expires_at=r["expires_at"].isoformat(),
    )


@router.get("/{org_id}/invites", response_model=InvitesListResponse)
async def list_invites(
    org_id: str,
    user: dict[str, Any] = Depends(current_user),
) -> InvitesListResponse:
    """List pending invites for an org (owner/admin only)."""
    await _require_manage(str(user["id"]), org_id)
    rows = await fetch(
        "SELECT id, email, role, status, token, invited_by, created_at, expires_at "
        "FROM org_invites WHERE org_id = $1::uuid AND status = 'pending' ORDER BY created_at DESC",
        org_id,
    )
    return InvitesListResponse(invites=[_invite_row_to_out(dict(r)) for r in rows])


@router.post("/{org_id}/invites", response_model=CreatedInviteOut, status_code=201)
async def create_invite(
    org_id: str,
    body: CreateInviteIn,
    user: dict[str, Any] = Depends(current_user),
) -> CreatedInviteOut:
    """Create a pending invite for an email + role (owner/admin only).

    409 ``already_member`` when the address is already in the org, and 409
    ``already_invited`` when it has an unexpired pending invite (use
    ``POST .../send-email`` or ``GET .../link`` for it, or revoke it first). An
    EXPIRED pending invite is refreshed in place: new token, role and 14 more
    days (the UI's Resend).

    Returns the invite incl. its `token`; the frontend builds the accept link
    (`/invite/<token>`). The invite email (purpose ``org_invite``) is sent in
    the background when outbound email is on; ``email_queued`` says whether a
    send was queued, not whether it was delivered.

    The invite is always created (or its token rotated) first. The email is
    then skipped, never refused with 429, when this address was emailed in the
    last few minutes or the inviter's / org's hourly cap is used up
    (``consume_invite_email``); ``email_skipped`` gives the reason and the
    admin shares the link themselves."""
    manager = await _require_manage(str(user["id"]), org_id)
    email = body.email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise AppError("invalid_request", "A valid email address is required.", 400)
    if body.role not in VALID_ROLES:
        raise AppError("invalid_request", f"Role must be one of {VALID_ROLES}.", 400)
    if body.role == "owner" and manager["role"] != "owner":
        raise AppError("forbidden", "Only an owner can invite another owner.", 403)

    # Already a member of this org?
    existing_member = await fetchrow(
        "SELECT 1 FROM org_members om JOIN users u ON u.id = om.user_id "
        "WHERE om.org_id = $1::uuid AND lower(u.email) = $2",
        org_id, email,
    )
    if existing_member is not None:
        raise AppError("already_member", "That person is already a member of this org.", 409)

    # One pending invite per org+email (partial unique index). An ACTIVE one is
    # refused: re-inviting would rotate its token and break the link already
    # sent. The row actions cover that (Send email again, Copy link, Revoke then
    # invite to change the role). An EXPIRED one is refreshed in place (Resend).
    existing = await fetchrow(
        "SELECT id, (expires_at > now()) AS active FROM org_invites "
        "WHERE org_id = $1::uuid AND lower(email) = $2 AND status = 'pending'",
        org_id, email,
    )
    if existing is not None and existing["active"]:
        raise AppError(
            "already_invited",
            "That address already has a pending invite. Use Send email again or Copy link "
            "on it, or revoke it first to change the role.",
            409,
        )

    token = secrets.token_urlsafe(32)
    if existing is not None:
        row = await fetchrow(
            "UPDATE org_invites SET role = $2, token = $3, invited_by = $4::uuid, "
            "created_at = now(), expires_at = now() + INTERVAL '14 days' "
            "WHERE id = $1 RETURNING id, email, role, status, token, invited_by, created_at, expires_at",
            existing["id"], body.role, token, str(user["id"]),
        )
    else:
        row = await fetchrow(
            "INSERT INTO org_invites (org_id, email, role, token, invited_by) "
            "VALUES ($1::uuid, $2, $3, $4, $5::uuid) "
            "RETURNING id, email, role, status, token, invited_by, created_at, expires_at",
            org_id, email, body.role, token, str(user["id"]),
        )
    out = _invite_row_to_out(dict(row), with_token=True)
    skipped = _queue_invite_email(
        invite_id=out.id,
        org_id=org_id,
        inviter_id=str(user["id"]),
        to=out.email,
        token=token,
        role=out.role,
        inviter=str(user.get("name") or user.get("email") or "").strip(),
        expires_at=out.expires_at,
    )
    return CreatedInviteOut(
        **out.model_dump(), email_queued=skipped is None, email_skipped=skipped
    )


@router.get("/{org_id}/invites/{invite_id}/link", response_model=InviteLinkOut)
async def get_invite_link(
    org_id: str,
    invite_id: str,
    user: dict[str, Any] = Depends(current_user),
) -> InviteLinkOut:
    """Return the CURRENT accept-link token of a pending invite (owner/admin only).

    Read-only: the token is not rotated and no email is sent, so a link that
    was already emailed or shared keeps working. Managers could always get a
    working link by re-inviting; this just avoids breaking the earlier one."""
    await _require_manage(str(user["id"]), org_id)
    try:
        uuid.UUID(invite_id)
    except ValueError:
        raise AppError("not_found", "Invite not found.", 404) from None
    row = await fetchrow(
        "SELECT token FROM org_invites WHERE id = $1::uuid AND org_id = $2::uuid "
        "AND status = 'pending' AND expires_at > now()",
        invite_id, org_id,
    )
    if row is None or not row["token"]:
        raise AppError(
            "not_found", "Invite not found or expired. Invite them again for a new link.", 404
        )
    return InviteLinkOut(token=str(row["token"]))


@router.post("/{org_id}/invites/{invite_id}/send-email", response_model=InviteEmailOut)
async def send_invite_email(
    org_id: str,
    invite_id: str,
    user: dict[str, Any] = Depends(current_user),
) -> InviteEmailOut:
    """Email a pending, unexpired invite again with its CURRENT link (owner/admin only).

    For "I can't find the email": unlike inviting the address again, nothing
    in the invite changes (token, expires_at and created_at stay as they are),
    so a link already emailed or shared keeps working. The send counts towards
    the same invite email caps as a new invite (``consume_invite_email``); when
    a cap or the cooldown applies, ``email_skipped`` says so and nothing is sent.
    Expired invites 404 like ``GET .../link``: invite them again instead."""
    await _require_manage(str(user["id"]), org_id)
    try:
        uuid.UUID(invite_id)
    except ValueError:
        raise AppError("not_found", "Invite not found.", 404) from None
    row = await fetchrow(
        "SELECT id, email, role, token, expires_at FROM org_invites "
        "WHERE id = $1::uuid AND org_id = $2::uuid "
        "AND status = 'pending' AND expires_at > now()",
        invite_id, org_id,
    )
    if row is None or not row["token"]:
        raise AppError(
            "not_found", "Invite not found or expired. Invite them again for a new link.", 404
        )
    expires_at = row["expires_at"]
    skipped = _queue_invite_email(
        invite_id=str(row["id"]),
        org_id=org_id,
        inviter_id=str(user["id"]),
        to=str(row["email"]),
        token=str(row["token"]),
        role=str(row["role"]),
        inviter=str(user.get("name") or user.get("email") or "").strip(),
        expires_at=expires_at.isoformat() if hasattr(expires_at, "isoformat") else expires_at,
    )
    return InviteEmailOut(email_queued=skipped is None, email_skipped=skipped)


# Keeps background send tasks alive until they finish (asyncio only holds
# weak references to tasks).
_invite_email_tasks: set[asyncio.Task[None]] = set()


def _queue_invite_email(
    *, invite_id: str, org_id: str, inviter_id: str, to: str, token: str, role: str,
    inviter: str, expires_at: str | None = None,
) -> Literal["off", "cooldown", "limit"] | None:
    """Queue the invite email in the background. Never raises.

    Returns None when the send was queued with a real mail transport (not that
    it was delivered), otherwise why it was skipped: ``"off"`` when outbound
    email is off for ``org_invite`` (no SMTP_HOST, or EMAIL_ALLOWED_PURPOSES
    leaves it out) or queuing failed, ``"cooldown"`` / ``"limit"`` when
    ``consume_invite_email`` refuses. The caps are only counted when a real
    transport exists, so they track emails, not API calls.
    """
    try:
        from app.jobs.report import NullSender, get_default_sender  # noqa: PLC0415
        from app.middleware.ratelimit import consume_invite_email  # noqa: PLC0415

        sender = get_default_sender(purpose="org_invite")
        if isinstance(sender, NullSender):
            logger.info(
                "org invite %s (org %s): email skipped, outbound email is off for "
                "org_invite (SMTP_HOST is not set, or EMAIL_ALLOWED_PURPOSES leaves it out)",
                invite_id, org_id,
            )
            return "off"
        allowed, reason = consume_invite_email(org_id, inviter_id, to)
        if not allowed:
            logger.info(
                "org invite %s (org %s): email skipped (%s): %s",
                invite_id, org_id, reason,
                "this address was emailed an invite in the last few minutes"
                if reason == "cooldown"
                else "hourly invite email cap reached for the inviter or org",
            )
            return reason  # type: ignore[return-value]
        task = asyncio.create_task(
            _send_org_invite(sender, invite_id=invite_id, org_id=org_id, to=to,
                             token=token, role=role, inviter=inviter, expires_at=expires_at)
        )
        _invite_email_tasks.add(task)
        task.add_done_callback(_invite_email_tasks.discard)
        logger.info("org invite %s (org %s): email queued", invite_id, org_id)
        return None
    except Exception:
        logger.exception("org invite %s (org %s): could not queue email", invite_id, org_id)
        return "off"


async def _send_org_invite(
    sender: Any, *, invite_id: str, org_id: str, to: str, token: str, role: str, inviter: str,
    expires_at: str | None = None,
) -> None:
    """Send one invite email. Never raises; a failed send keeps the invite."""
    try:
        from app.config import get_settings  # noqa: PLC0415
        from app.email.templates import inline_images, render_org_invite  # noqa: PLC0415

        # Cleaned: a CR/LF in the name would make the Subject header invalid
        # and the send fail after email_queued was already reported.
        org_name = _email_display(await _get_org_name(org_id)) or "an organization"
        link = f"{get_settings().FRONTEND_URL.rstrip('/')}/invite/{token}"
        await asyncio.to_thread(
            sender.send,
            to=to,
            subject=f"You're invited to join {org_name} on Nubi",
            body=_invite_email_body(
                link, org_name=org_name, role=role, inviter=inviter, expires_at=expires_at
            ),
            html=render_org_invite(
                link, org_name=org_name, role=role, inviter=inviter, expires_at=expires_at
            ),
            inline_images=inline_images(),
        )
    except Exception:
        logger.warning(
            "org invite %s (org %s): email failed", invite_id, org_id, exc_info=True
        )


def _invite_email_body(
    link: str, *, org_name: str, role: str, inviter: str, expires_at: str | None = None
) -> str:
    from app.email.templates import with_article  # noqa: PLC0415

    who = _email_display(inviter) or "Someone"
    org_name = _email_display(org_name) or "an organization"
    when = "within 14 days"
    if expires_at:
        from datetime import datetime, timezone  # noqa: PLC0415

        try:
            dt = datetime.fromisoformat(str(expires_at)).astimezone(timezone.utc)
            when = f"before {dt.strftime('%B')} {dt.day}, {dt.year} (UTC)"
        except ValueError:
            pass
    return (
        f"{who} invited you to join {org_name} on Nubi as {with_article(role)}.\n\n"
        f"To accept, open this link {when} and sign in (or create an "
        "account) with this email address:\n\n"
        f"{link}\n\n"
        "If you did not expect this invite, you can ignore this email.\n"
    )


@router.delete("/{org_id}/invites/{invite_id}", status_code=204)
async def revoke_invite(
    org_id: str,
    invite_id: str,
    user: dict[str, Any] = Depends(current_user),
) -> None:
    """Revoke a pending invite (owner/admin only)."""
    await _require_manage(str(user["id"]), org_id)
    await execute(
        "UPDATE org_invites SET status = 'revoked' WHERE id = $1::uuid AND org_id = $2::uuid AND status = 'pending'",
        invite_id, org_id,
    )


@router.get("/invites/{token}", response_model=InvitePreview)
async def preview_invite(
    token: str,
    user: dict[str, Any] = Depends(current_user),
) -> InvitePreview:
    """Preview an invite by its token (any authenticated user). Used by the
    accept page to show which org + role the invite grants."""
    row = await fetchrow(
        "SELECT i.org_id, i.role, i.email, i.status, i.expires_at, o.name AS org_name "
        "FROM org_invites i JOIN orgs o ON o.id = i.org_id WHERE i.token = $1",
        token,
    )
    if row is None:
        raise AppError("not_found", "Invite not found.", 404)
    return InvitePreview(
        org_id=str(row["org_id"]),
        org_name=row["org_name"],
        role=row["role"],
        email=str(row["email"]),
        status=row["status"],
    )


@router.post("/invites/{token}/accept", response_model=OrgDetailResponse)
async def accept_invite(
    token: str,
    user: dict[str, Any] = Depends(current_user),
) -> OrgDetailResponse:
    """Accept an invite: join the org with the invited role.

    Acceptance needs the invite's secret link AND an account whose address is
    the one that was invited, before the invite expires. Someone who is
    already a member keeps the role they have — accepting an invite never
    raises or lowers an existing role.
    """
    from datetime import datetime, timezone  # noqa: PLC0415

    user_id = str(user["id"])
    row = await fetchrow(
        "SELECT id, org_id, role, status, email, expires_at FROM org_invites WHERE token = $1",
        token,
    )
    if row is None:
        raise AppError("not_found", "Invite not found.", 404)
    if row["status"] != "pending":
        raise AppError("invite_unavailable", f"This invite is {row['status']}.", 409)

    expires_at = row["expires_at"]
    if expires_at is not None:
        if not isinstance(expires_at, datetime):
            expires_at = datetime.fromisoformat(str(expires_at))
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(tz=timezone.utc):
            raise AppError("invite_unavailable", "This invite has expired.", 409)

    if str(user.get("email") or "").strip().lower() != str(row["email"] or "").strip().lower():
        raise AppError(
            "forbidden", "This invite was sent to a different email address.", 403
        )

    org_id = str(row["org_id"])
    role = await _member_role(user_id, org_id)
    if role is None:
        role = row["role"]
        await execute(
            "INSERT INTO org_members (org_id, user_id, role) VALUES ($1::uuid, $2::uuid, $3) "
            "ON CONFLICT (org_id, user_id) DO NOTHING",
            org_id, user_id, role,
        )
    await execute(
        "UPDATE org_invites SET status = 'accepted', accepted_at = now() WHERE id = $1",
        row["id"],
    )
    org_name = await _get_org_name(org_id) or "Organization"
    return OrgDetailResponse(id=org_id, name=org_name, role=role)


async def _member_role(user_id: str, org_id: str) -> str | None:
    """The caller's current role in *org_id*, or ``None`` if not a member."""
    row = await fetchrow(
        "SELECT role FROM org_members WHERE org_id = $1::uuid AND user_id = $2::uuid",
        org_id, user_id,
    )
    return row["role"] if row else None


# ── Register on the shared api_router ─────────────────────────────────────────
# Runs at import time (api_router imported at the top of this module).
api_router.include_router(router)
