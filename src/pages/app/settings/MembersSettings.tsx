/**
 * MembersSettings — manage organisation members and pending invites.
 *
 * Org-scoped (lives in the "Organization" group of the settings sidebar).
 * Extracted from OrgSettings so members get a first-class, prominent section.
 *
 * Calls (unchanged): lib/members.js
 *   listMembers / updateMemberRole / removeMember
 *   listInvites / createInvite / revokeInvite / getInviteLink / inviteLink
 */

import { useEffect, useRef, useState } from 'react'
import {
  Loader2,
  Trash2,
  UserPlus,
  Copy,
  Check,
  Mail,
  Users,
} from 'lucide-react'
import { useOrg } from '../../../contexts/OrgContext.jsx'
import { useAuth } from '../../../contexts/AuthContext.jsx'
import {
  ORG_ROLES,
  listMembers,
  updateMemberRole,
  removeMember,
  listInvites,
  createInvite,
  revokeInvite,
  getInviteLink,
  sendInviteEmail,
  inviteLink,
} from '../../../lib/members.js'
import { useAsyncLoad } from '../../../hooks/useAsyncLoad.js'
import { SettingsPageHeader, SettingsCard, PrimaryButton } from './SettingsUI.jsx'
import { isValidEmail } from '../../../shell/shellLogic.js'
import Button from '../../../components/ui/Button.jsx'
import Tag from '../../../components/ui/Tag.jsx'
import Input, { Select } from '../../../components/ui/Input.jsx'
import EmptyState from '../../../components/ui/EmptyState.jsx'
import Skeleton from '../../../components/ui/Skeleton.jsx'

const MANAGE_ROLES = ['owner', 'admin']

/** Shown when the clipboard can't be written (e.g. not a secure origin, or the
 *  browser refused): the link, pre-selected, to copy by hand. */
function ManualLink({ url }) {
  return (
    <div className="basis-full mt-2 space-y-1">
      <label className="block text-xs text-muted">
        Couldn&apos;t copy automatically. Copy this link:
        <input
          type="text"
          readOnly
          autoFocus
          value={url}
          onFocus={(e) => e.target.select()}
          className="nubi-input nubi-input-sm mt-1 w-full font-mono"
        />
      </label>
    </div>
  )
}

/** { id, email, emailQueued, skipped, rotated } from a create-invite (or
 *  send-email) response. rotated: false when the link was NOT replaced (Send
 *  email again), so the cooldown copy doesn't claim the old link broke. */
function noticeFrom(created, { rotated = true } = {}) {
  return {
    id: created.id,
    email: created.email,
    emailQueued: created.email_queued === true,
    skipped: created.email_skipped ?? null,
    rotated,
  }
}

/** What happened to the invite email (sent / cooldown / limit / off). Shared
 *  by the top-card notice (new invite) and the row notice (Resend). */
function InviteEmailStatus({ notice }) {
  const who = <strong>{notice.email}</strong>
  if (notice.emailQueued) return <>Invite email on its way to {who}. You can also copy the link.</>
  if (notice.skipped === 'cooldown' && notice.rotated === false) {
    return <>{who} was emailed an invite a few minutes ago, so no email was sent. The link in that email still works, or copy it and send it yourself.</>
  }
  if (notice.skipped === 'cooldown') {
    return <>A new link was made, but {who} was emailed an invite a few minutes ago, so no email was sent. The earlier email&apos;s link no longer works: copy this link and send it yourself.</>
  }
  if (notice.skipped === 'limit') {
    return <>The hourly limit for invite emails has been reached, so none was sent. Copy the link and send it to {who} yourself.</>
  }
  return <>Email isn&apos;t set up for invites, so none was sent. Copy the link and send it to {who} yourself.</>
}

/** A pending invite past its expires_at: its link no longer works. */
function isExpired(inv) {
  const t = inv?.expires_at ? new Date(inv.expires_at).getTime() : NaN
  return Number.isFinite(t) && t <= Date.now()
}

function formatDate(iso) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? ''
    : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function Avatar({ name = undefined, email = undefined }) {
  const initial = (name || email || '?').trim().charAt(0).toUpperCase()
  return (
    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-frame-line bg-surface-2 text-xs font-semibold text-muted" aria-hidden="true">
      {initial}
    </div>
  )
}

export default function MembersSettings() {
  const { activeOrg } = useOrg()
  const { user } = useAuth()
  const orgId = activeOrg?.id ?? null
  const currentRole = activeOrg?.role
  const currentUserId = user?.id
  const canManage = MANAGE_ROLES.includes(currentRole)
  const isPersonal = !orgId || orgId === 'personal'

  const { data: membersData, loading, error: loadErrorObj, reload: refreshMembers } = useAsyncLoad(
    async () => {
      if (!orgId || orgId === 'personal') return { members: [], invites: [] }
      const [m, inv] = await Promise.all([
        listMembers(orgId),
        canManage ? listInvites(orgId) : Promise.resolve([]),
      ])
      return { members: m, invites: inv }
    },
    [orgId, canManage]
  )
  // Back on this tab: reload, so invites accepted, revoked, re-sent or expired
  // meanwhile (e.g. by another admin) show their current state. No polling.
  useEffect(() => {
    function onVisible() {
      if (document.visibilityState === 'visible') refreshMembers()
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [refreshMembers])
  const members = membersData?.members ?? []
  const invites = membersData?.invites ?? []
  const loadError = !loading && loadErrorObj ? (loadErrorObj?.message ?? 'Failed to load members.') : null

  const [err, setErr] = useState(null)
  const [busyRow, setBusyRow] = useState(null)

  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteRole, setInviteRole] = useState('member')
  const [inviting, setInviting] = useState(false)
  const [copiedToken, setCopiedToken] = useState(null)
  // { id, email, emailQueued, skipped } for the invite just created / re-sent.
  // skipped: why no email went out — 'off' | 'cooldown' | 'limit' (or null).
  const [inviteNotice, setInviteNotice] = useState(null)
  // { id, url } when the clipboard write failed and the link is shown instead.
  const [manualLink, setManualLink] = useState(null)
  const [copyingId, setCopyingId] = useState(null)
  const [resendingId, setResendingId] = useState(null)
  // Email status for the row just resent (shown on that row, not the top card).
  // Cleared by another Resend or any other action that reloads the list.
  const [rowNotice, setRowNotice] = useState(null)
  const inviteEmailRef = useRef(null)

  function focusInvite() {
    inviteEmailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    inviteEmailRef.current?.focus()
  }

  const ownerCount = members.filter((m) => m.role === 'owner').length

  // The form can't invite an address that is already a member or already has
  // an unexpired invite (the server answers 409); say so before submitting.
  const typedEmail = inviteEmail.trim().toLowerCase()
  const dupMember = typedEmail
    ? members.find((m) => String(m.email ?? '').toLowerCase() === typedEmail)
    : null
  const dupInvite = typedEmail
    ? invites.find((i) => !isExpired(i) && String(i.email ?? '').toLowerCase() === typedEmail)
    : null

  async function changeRole(m, role) {
    if (role === m.role) return
    setErr(null); setBusyRow(m.user_id); setRowNotice(null)
    try { await updateMemberRole(orgId, m.user_id, role); refreshMembers() }
    catch (e) { setErr(e?.message ?? 'Failed to update role.') }
    finally { setBusyRow(null) }
  }

  async function handleRemove(m) {
    setErr(null); setBusyRow(m.user_id); setRowNotice(null)
    try { await removeMember(orgId, m.user_id); refreshMembers() }
    catch (e) { setErr(e?.message ?? 'Failed to remove member.') }
    finally { setBusyRow(null) }
  }

  async function sendInvite(e) {
    e.preventDefault()
    setErr(null); setInviting(true); setInviteNotice(null); setManualLink(null); setRowNotice(null)
    try {
      const created = await createInvite(orgId, inviteEmail.trim(), inviteRole)
      setInviteNotice(noticeFrom(created))
      setInviteEmail(''); refreshMembers()
    }
    catch (e2) {
      // already_invited / already_member carry a specific server message.
      setErr(e2?.message ?? 'Failed to create invite.')
      // Invited by someone else meanwhile: reload so the hint and row appear.
      if (e2?.payload?.error?.code === 'already_invited') refreshMembers()
    }
    finally { setInviting(false) }
  }

  // An expired invite can't be copied (its link no longer works). Resend
  // re-invites the same address and role: a fresh link, 14 more days, and an
  // email under the usual invite email limits. The outcome is shown on that
  // row (the invite keeps its id), not in the top card.
  async function handleResend(inv) {
    setErr(null); setManualLink(null); setRowNotice(null); setResendingId(inv.id)
    try {
      const created = await createInvite(orgId, inv.email, inv.role)
      setRowNotice(noticeFrom(created))
      refreshMembers()
    }
    catch (e) { setErr(e?.message ?? 'Failed to resend invite.') }
    finally { setResendingId(null) }
  }

  // "Can't find the email" on an active invite: the same link again (no
  // rotation, same expiry), under the same limits. resendingId doubles as its
  // busy flag: a row shows either Resend (expired) or this, never both.
  async function handleSendAgain(inv) {
    setErr(null); setManualLink(null); setRowNotice(null); setResendingId(inv.id)
    try {
      const res = await sendInviteEmail(orgId, inv.id)
      setRowNotice(noticeFrom({ ...res, id: inv.id, email: inv.email }, { rotated: false }))
    }
    catch (e) {
      // Most likely expired or revoked meanwhile: reload to show its real state.
      setErr(e?.message ?? 'Failed to send the invite email.')
      refreshMembers()
    }
    finally { setResendingId(null) }
  }

  async function handleRevoke(inv) {
    setErr(null); setBusyRow(inv.id)
    try {
      await revokeInvite(orgId, inv.id)
      // Nothing may keep showing or copying the revoked link.
      setInviteNotice((n) => (n?.id === inv.id ? null : n))
      setRowNotice(null)
      setManualLink((m) => (m?.id === inv.id ? null : m))
      setCopiedToken((c) => (c === inv.id ? null : c))
      refreshMembers()
    }
    catch (e) { setErr(e?.message ?? 'Failed to revoke invite.') }
    finally { setBusyRow(null) }
  }

  // The pending list never carries the secret link, and none is cached here:
  // every copy fetches the invite's CURRENT link (read-only, no rotation), so
  // a re-invite from another tab or admin, or a revoke, can't leave a dead
  // link behind a "Copied" tick.
  async function copyLink(inv) {
    setErr(null); setManualLink(null)
    let token = null
    setCopyingId(inv.id)
    try { token = (await getInviteLink(orgId, inv.id))?.token ?? null }
    catch (e) { setErr(e?.message ?? 'Could not get the invite link.'); return }
    finally { setCopyingId(null) }
    if (!token) { setErr('Could not get the invite link.'); return }
    const url = inviteLink(token)
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable')
      await navigator.clipboard.writeText(url)
      setCopiedToken(inv.id)
      setTimeout(() => setCopiedToken(null), 2000)
    } catch {
      // Insecure origin, or the browser refused (e.g. the click's user
      // activation lapsed during the fetch): show the link to copy by hand.
      setManualLink({ id: inv.id, url })
    }
  }

  const selectCls = 'nubi-input nubi-select nubi-input-sm w-auto'

  if (isPersonal) {
    return (
      <div>
        <SettingsPageHeader
          title="Members"
          description="Invite teammates and manage their roles."
        />
        <SettingsCard>
          <p className="text-sm text-muted">
            The personal workspace has no members. Create an organisation to collaborate
            with your team.
          </p>
        </SettingsCard>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <SettingsPageHeader
        title="Members"
        description={`People with access to ${activeOrg?.name ?? 'this organisation'} and their roles.`}
      />

      {err && (
        <p className="nubi-notice nubi-notice-error m-0 text-xs" role="alert">
          {err}
        </p>
      )}

      {/* Invite — managers only */}
      {canManage && (
        <SettingsCard
          title="Invite a teammate"
          description="We email the invite link when email is set up for this deployment. You can always copy the link and share it yourself."
        >
          <form onSubmit={sendInvite} className="flex flex-col sm:flex-row gap-2">
            <div className="relative flex-1">
              <label htmlFor="invite-email" className="sr-only">Teammate email address</label>
              <Input
                id="invite-email"
                ref={inviteEmailRef}
                type="email"
                required
                icon={<Mail size={14} />}
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="teammate@example.com"
              />
            </div>
            <Select
              className="w-full sm:w-36"
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value)}
              aria-label="Invite role"
              options={ORG_ROLES.filter((r) => r !== 'owner' || currentRole === 'owner')}
            />
            <PrimaryButton type="submit" busy={inviting} disabled={inviting || !isValidEmail(inviteEmail) || !!dupInvite || !!dupMember} className="shrink-0">
              {!inviting && <UserPlus size={14} />}
              Invite
            </PrimaryButton>
          </form>
          {(dupMember || dupInvite) && (
            <p className="nubi-notice nubi-notice-warning mt-3 mb-0 flex flex-wrap items-center gap-2 text-xs" role="status">
              <span className="flex-1 min-w-0">
                {dupMember
                  ? <><strong>{inviteEmail.trim()}</strong> is already a member of this org.</>
                  : <><strong>{inviteEmail.trim()}</strong> already has a pending invite. Use <strong>Send email again</strong> or <strong>Copy link</strong> on it below, or revoke it first to change the role.</>}
              </span>
              {!dupMember && dupInvite && (
                <Button
                  variant="secondary"
                  size="xs"
                  onClick={() => document.getElementById(`invite-row-${dupInvite.id}`)
                    ?.scrollIntoView({ behavior: 'smooth', block: 'center' })}
                >
                  Show invite
                </Button>
              )}
            </p>
          )}
          {inviteNotice && (
            <div
              className={`nubi-notice ${inviteNotice.emailQueued ? 'nubi-notice-success' : 'nubi-notice-warning'} mt-3 flex flex-wrap items-center gap-2 text-xs`}
              role="status"
            >
              <span className="flex-1 min-w-0">
                <InviteEmailStatus notice={inviteNotice} />
              </span>
              <Button
                variant="secondary"
                size="xs"
                onClick={() => copyLink(inviteNotice)}
                disabled={copyingId === inviteNotice.id}
                aria-label={copiedToken === inviteNotice.id ? 'Invite link copied' : `Copy invite link for ${inviteNotice.email}`}
              >
                {copiedToken === inviteNotice.id ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                {copiedToken === inviteNotice.id ? 'Copied' : 'Copy link'}
              </Button>
              {manualLink?.id === inviteNotice.id && <ManualLink url={manualLink.url} />}
            </div>
          )}
        </SettingsCard>
      )}

      {/* Member list */}
      <SettingsCard
        title={`Members${loading ? '' : ` (${members.length})`}`}
        description={canManage
          ? 'Change roles or remove members. The last owner cannot be demoted or removed.'
          : 'View only — ask an owner or admin to manage members.'}
      >
        {loading ? (
          <div className="space-y-2" aria-hidden="true">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : loadError ? (
          <div className="flex items-center justify-between gap-3 py-2">
            <p className="text-xs text-danger" role="alert">{loadError}</p>
            <Button variant="secondary" size="xs" onClick={refreshMembers}>Retry</Button>
          </div>
        ) : members.length === 0 ? (
          <EmptyState
            compact
            icon={<Users size={18} />}
            title="No members yet"
            description="Members can open and edit boards. Viewers are free and do not need a seat."
            action={canManage ? <Button variant="secondary" onClick={focusInvite}>Invite a member</Button> : undefined}
          />
        ) : (
          <ul className="divide-y divide-border -my-2">
            {members.map((m) => {
              const isSelf = m.user_id === currentUserId
              const isLastOwner = m.role === 'owner' && ownerCount <= 1
              const rowBusy = busyRow === m.user_id
              return (
                <li key={m.user_id} className="flex items-center gap-3 py-3">
                  <Avatar name={m.name} email={m.email} />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm text-fg truncate" title={m.name || m.email}>
                      {m.name || m.email}
                      {isSelf && <span className="text-muted"> (you)</span>}
                    </p>
                    {m.name && <p className="text-xs text-muted truncate" title={m.email}>{m.email}</p>}
                  </div>
                  {canManage ? (
                    <select
                      className={selectCls}
                      value={m.role}
                      disabled={rowBusy || isLastOwner}
                      title={isLastOwner ? 'The last owner cannot be demoted' : undefined}
                      aria-label={`Change role for ${m.name || m.email}`}
                      onChange={(e) => changeRole(m, e.target.value)}
                    >
                      {ORG_ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
                    </select>
                  ) : (
                    <Tag variant={m.role === 'owner' ? 'ink' : 'neutral'}>{m.role}</Tag>
                  )}
                  {canManage && (
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      onClick={() => handleRemove(m)}
                      disabled={rowBusy || isLastOwner}
                      title={isLastOwner ? 'The last owner cannot be removed' : 'Remove member'}
                      aria-label={isLastOwner ? 'The last owner cannot be removed' : `Remove ${m.name || m.email}`}
                    >
                      {rowBusy ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />}
                    </Button>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </SettingsCard>

      {/* Pending invites — managers only */}
      {canManage && !loading && invites.length > 0 && (
        <SettingsCard
          title={`Pending invites (${invites.length})`}
          description="Invites that have been created but not yet accepted."
        >
          <ul className="divide-y divide-border -my-2">
            {invites.map((inv) => {
              const expired = isExpired(inv)
              return (
              <li key={inv.id} id={`invite-row-${inv.id}`} className="flex flex-wrap items-center gap-2 py-3">
                <Avatar email={inv.email} />
                <div className="min-w-0 flex-1">
                  <p className="text-sm text-fg truncate" title={inv.email}>{inv.email}</p>
                  <p className="text-[11px] text-muted flex flex-wrap items-center gap-1.5">
                    <span className="capitalize">role: {inv.role}</span>
                    {expired && (
                      <>
                        <Tag variant="warning">Expired</Tag>
                        <span>{formatDate(inv.expires_at)}</span>
                      </>
                    )}
                  </p>
                </div>
                {expired ? (
                  <Button
                    variant="secondary"
                    size="xs"
                    onClick={() => handleResend(inv)}
                    disabled={resendingId === inv.id}
                    title="Send a fresh link, valid for 14 more days"
                    aria-label={`Resend invite to ${inv.email}`}
                  >
                    {resendingId === inv.id
                      ? <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                      : <Mail size={13} aria-hidden="true" />}
                    Resend
                  </Button>
                ) : (
                <>
                <Button
                  variant="ghost"
                  size="xs"
                  onClick={() => handleSendAgain(inv)}
                  disabled={resendingId === inv.id}
                  title="Email the same link again (it keeps working, expiry unchanged)"
                  aria-label={`Send invite email again to ${inv.email}`}
                >
                  {resendingId === inv.id
                    ? <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                    : <Mail size={13} aria-hidden="true" />}
                  Send email again
                </Button>
                <Button
                  variant="secondary"
                  size="xs"
                  onClick={() => copyLink(inv)}
                  disabled={copyingId === inv.id}
                  aria-label={copiedToken === inv.id ? 'Invite link copied' : `Copy invite link for ${inv.email}`}
                >
                  {copyingId === inv.id
                    ? <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                    : copiedToken === inv.id ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                  {copiedToken === inv.id ? 'Copied' : 'Copy link'}
                </Button>
                </>
                )}
                <Button
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => handleRevoke(inv)}
                  disabled={busyRow === inv.id}
                  title="Revoke invite"
                  aria-label={`Revoke invite for ${inv.email}`}
                >
                  {busyRow === inv.id ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Trash2 size={13} aria-hidden="true" />}
                </Button>
                {manualLink?.id === inv.id && inviteNotice?.id !== inv.id && <ManualLink url={manualLink.url} />}
                {/* Always rendered (empty when idle) so screen readers announce the Resend outcome. */}
                <div
                  role="status"
                  aria-live="polite"
                  className={rowNotice?.id === inv.id
                    ? `nubi-notice ${rowNotice.emailQueued ? 'nubi-notice-success' : 'nubi-notice-warning'} basis-full text-xs`
                    : 'sr-only'}
                >
                  {rowNotice?.id === inv.id && <InviteEmailStatus notice={rowNotice} />}
                </div>
              </li>
              )
            })}
          </ul>
        </SettingsCard>
      )}
    </div>
  )
}
