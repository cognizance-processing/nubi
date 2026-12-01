# Organization & settings

Everything that controls who can use your workspace, what they can do in it, and how Nubi authenticates embedded viewers lives under **Settings**. Open it from the bottom of the left sidebar.

Settings use a two-column layout: a sticky sidebar on the left, grouped by scope, and the active section on the right.

![Settings — grouped sidebar with Account, Organization, and Project scopes; the Organization → General section active](/docs/screenshots/settings-organization.webp)

| Group | Nav item | Route | What it controls |
|---|---|---|---|
| **Account** | Profile | `/settings/profile` | Your display name and avatar |
| **Organization** | General | `/settings/organization` | Org name, avatar, deletion |
| **Organization** | Members | `/settings/members` | Invites, roles, removals |
| **Organization** | Integrations | `/settings/integrations` | Connected email integration for outbound alerts |
| **Organization** | Security | `/settings/security` | Embed JWT issuers (host-signed token trust) |
| **Organization** | Usage | `/settings/usage` | Read-only usage metering for the org |
| **Organization** | Billing *(Nubi Cloud only)* | `/billing` | Plan, wallet, invoices — link-out, shown only when billing is enabled |
| **Project** | General | `/settings/project` | Project name, Git sync, deletion |

Two notes on what lives where:

- **Secrets** are managed under **Flows → Secrets**, not here.
- **Billing** is a separate top-level page (`/billing`) and only appears on Nubi Cloud — the sidebar shows it as a link-out when the billing feature is enabled. **Usage**, by contrast, is open-core and lives right here in Settings; the old standalone `/usage` page redirects to `/settings/usage`. See [Billing & Usage](/docs/billing-and-usage).

---

## Account — your profile

**Settings → Profile** manages how you appear to teammates. It is account-wide and follows you across every organization you belong to.

You can change:

- **Avatar** — defaults to your Google profile picture. Set a custom URL or upload a file to override it.
- **Display name** — shown in the member list and across the app.

Your **email address is read-only** here; it comes from how you signed in.

To update: open **Settings → Profile**, edit the fields, and click **Save profile**. A green **Saved** badge appears briefly to confirm.

---

## Organization — General

**Settings → Organization → General** manages the org's identity and (if needed) its deletion. Changes here affect all members.

> The **Personal** workspace is a special case — it cannot be renamed or deleted and has no member management. The controls below appear only for real organizations.

### Name and avatar

Owners and admins can update:

- **Organization avatar** — logo or image shown in the org switcher.
- **Organization name** — the display name visible to all members.

Edit the fields and click **Save changes**. Members and viewers see a read-only notice instead.

### Deleting an organization

The **Danger zone** is visible only to owners and admins.

Deleting an organization also deletes all of its projects and everything in them.

1. Click **Delete organisation**.
2. A confirmation dialog shows the full impact (projects, connectors, boards, queries and so on). Type the org's **exact name** to confirm.
3. Confirm. Nubi deletes the org and switches you to one of your remaining organizations.

This cannot be undone.

---

## Organization — Members

**Settings → Members** is a dedicated page for managing who's in the org. Owners and admins see two cards: the invite form at the top and the member list below. Members and viewers see the list but no edit controls ("View only — ask an owner or admin to manage members").

![Settings — Members: invite form, pending invites, and the member list with role dropdowns](/docs/screenshots/settings-members.webp)

### Roles

Nubi has four org roles in descending order of privilege:

| Role | Permissions |
|---|---|
| **owner** | Everything: manage members, branding, security, billing, delete org |
| **admin** | Manage members, branding, security, and all project content |
| **member** | Read and write project content (queries, dashboards, flows, secrets) |
| **viewer** | Read-only — cannot change anything |

The key line for daily work: **viewer is read-only; owner, admin, and member can all write.** Edit controls are hidden entirely for viewers on many screens.

### Invite a teammate

1. Enter the teammate's **email address**.
2. Choose the **role** they'll receive when they accept. Only owners can offer the **owner** role.
3. Click **Invite**.

Nubi emails the invite link to that address when outbound email is set up for your deployment (`SMTP_HOST`, and if `EMAIL_ALLOWED_PURPOSES` is set it must list `org_invite`). A notice under the form tells you which happened:

- **Invite email on its way** — the email was handed to the mail server. This does not confirm delivery; if it doesn't arrive, copy the link and send it yourself.
- **Email isn't set up for invites** — no email was sent. Click **Copy link** and send it to your teammate yourself.

The invite email has an **Accept invite** button and a plain-text version for mail clients that don't show HTML; both carry the same link.

You can't invite an address that is already a member, or that already has a pending invite which hasn't expired: the form says so and points you to the invite. Use that invite's **Send email again** or **Copy link** instead, or revoke it first if you need a different role. Once an invite has expired, inviting the address again (or **Resend**) sends a fresh link valid for 14 days.

To prevent spam, invite emails are limited: one per address every 10 minutes, 20 per hour per inviter and 50 per hour per org (configurable with the `NUBI_INVITE_EMAIL_COOLDOWN_MINUTES` and `NUBI_RATELIMIT_INVITE_EMAILS_PER_*_HOUR` settings, which apply while `NUBI_RATELIMIT_ENABLED` is on). Over a limit the invite is still created and the notice tells you to copy the link and send it yourself.

Invites last 14 days. To accept, your teammate opens the link and signs in, or creates an account, with the invited email address. They then join the org with the invited role.

Pending invites appear in a **Pending invites** card. From there you can:

- **Copy link** — copies the invite's current link to your clipboard, including after a page refresh. It does not create a new link or send another email, so a link you already shared keeps working. If your browser blocks clipboard access, the link is shown so you can copy it by hand.
- **Send email again** — for an invite that hasn't expired, when your teammate can't find the email. It sends the same link again: the link already sent keeps working and the expiry date doesn't change. It counts towards the same invite email limits; if the email is skipped (for example, the address was emailed in the last 10 minutes), the row says so and you can copy the link instead. To give the invite a different role, revoke it and invite the address again.
- **Revoke** (trash icon) — cancels the invite immediately.
- **Resend** — shown instead of **Copy link** when an invite has passed its 14 days. The row is marked **Expired** with the date, because its link no longer works. Resend invites the same address with the same role again: a new link valid for 14 more days, emailed under the same invite email limits as any other invite (if the email is skipped, the notice tells you to copy the new link yourself).

### Change a member's role

On the member's row, pick a new role from the dropdown. The change saves immediately.

Constraints: the **last remaining owner cannot be demoted or removed** (controls are disabled). Only an owner can grant the **owner** role.

### Remove a member

Click the trash icon on the member's row. The last-owner protection applies here too.

---

## Organization — Integrations

**Settings → Integrations** connects the org's outbound notify channel. Nubi
is embedded BI, not a chat-ops platform, so **email** is the one supported
kind — the embedding host owns any Slack/Teams/etc. notifications it wants to
layer on top (see [Notifications & Integrations](/docs/notifications-and-integrations)
for why). A connected integration powers outbound alerts (watches, flow runs,
shares).

![Settings — Integrations: connected channels with Test / Enable / Edit / Delete controls, and the connect-a-channel picker](/docs/screenshots/settings-integrations.webp)

| Channel | How it sends | Fields |
|---|---|---|
| **Email** | App SMTP (or custom SMTP, per-integration) | Recipients (comma- or newline-separated) |

### Connect the email integration

1. In the **Connect a channel** card, click **Email** — the form opens with the recipient field.
2. Give it a **Name**, fill in the recipients, and click **Connect**. New integrations are enabled immediately.

### Secrets are write-only

Webhook URLs and access tokens are stored encrypted and **never shown again after saving** — not even when editing. When you edit a configured integration, the secret field shows `•••••••• (leave blank to keep)`: leave it empty to keep the stored secret, or type a new value to replace it.

### Manage a connected integration

Each connected integration is a row with:

- **Test** — sends a test message and shows the result inline (success or the error). Available to everyone, including viewers.
- **Enable / Disable** — pause a channel without deleting its configuration.
- **Edit** (pencil) — change the name or any field.
- **Delete** (trash) — asks for an inline **Confirm** before removing.

A **Not configured** badge appears on integrations whose secret hasn't been set yet.

Connecting, editing, enabling/disabling, and deleting require **write access** (owner, admin, or member). Viewers see the list and can send tests, but the edit controls are hidden.

See [Notifications & Integrations](/docs/notifications-and-integrations) for how alerts use these channels.

---

## Organization — Security

**Settings → Security** registers the public keys Nubi uses to verify **host-signed embed JWTs**. When you embed a Nubi dashboard in your own application, your backend signs a short-lived RS256 or ES256 JWT. Nubi verifies the signature against the public keys registered here before granting the viewer access.

With no issuers configured, host-signed embedding is off. Each enabled issuer you add trusts tokens that carry a matching `iss` claim and are signed with a key from that issuer's JWKS. Disable an issuer to pause trust without deleting the configuration.

Write access (owner, admin, or member) is required to create, edit, or delete issuers. Viewers can see the list but not modify it.

### What an issuer entry contains

| Field | Required | Notes |
|---|:---:|---|
| **Name** | Yes | Human label, e.g. `My App Production` |
| **Issuer** (`iss`) | Yes | The `iss` claim value your tokens carry, e.g. `https://myapp.example.com` |
| **JWKS URL** | — | A JWKS endpoint Nubi fetches and refreshes automatically — **recommended** |
| **Inline PEM / JWK** | — | Pasted public key; alternative to a JWKS URL |
| **Algorithms** | Yes | One or more of `RS256`, `RS384`, `RS512`, `ES256`, `ES384`, `ES512` |
| **Audience** (`aud`) | — | Optional expected `aud` claim value |
| **Enabled** | — | Toggle on/off without deleting |

Prefer a **JWKS URL** over an inline key — Nubi caches and rotates keys automatically, so key rotation on your side never requires touching Nubi.

### Add an issuer

1. Open **Settings → Security** and click **Add issuer** (or **Add your first issuer** from the empty state).
2. Enter a **Name** and the **Issuer** (`iss`) value.
3. Provide the signing key:
   - Paste a **JWKS URL** such as `https://myapp.example.com/.well-known/jwks.json`, or
   - Click **Or paste inline PEM / JWK** and paste the public key:

     ```
     -----BEGIN PUBLIC KEY-----
     MIIBIjANBgkqhkiG9w0BAQEFA...
     -----END PUBLIC KEY-----
     ```

4. Select the **Algorithms** your tokens use (tap the chips to toggle).
5. Optionally set an **Audience** (`aud`).
6. Leave **Enabled** on and click **Add issuer**.

A brief **Saved** confirmation appears and the issuer joins the list.

A token your backend mints, once decoded, looks like this:

```json
{
  "iss": "https://myapp.example.com",
  "aud": "nubi-embed",
  "sub": "viewer-42",
  "org": "my-org-id",
  "policies": { "tenant_id": "acme" },
  "exp": 1717920000
}
```

The `policies` object is a flat key/value map that Nubi injects as AST-level `WHERE` predicates — never string-concatenated into SQL.

### Edit, disable, or delete an issuer

- **Edit** — opens the form inline on that row to change any field.
- **Disable** — uncheck **Enabled** and save; the key stays registered but is ignored at verification time.
- **Delete** — removes the issuer entirely. You'll be warned that embed tokens signed by it will stop working immediately.

For the full embedding workflow — minting tokens, row-level security, and mounting `<nubi-dashboard>` — see [Embedding](/docs/embedding).

---

## Organization — Usage

**Settings → Usage** is read-only visibility into what the active org has consumed this period. It used to be a standalone page; the old `/usage` route now redirects here.

![Settings — Usage: per-metric cards with used / limit and a time-series chart for the selected metric](/docs/screenshots/settings-usage.webp)

Usage metering is **open-core** — every Nubi deployment has this page. It shows one card per metric (queries run, compute units, bytes scanned, flow runs, AI usage, embedded sessions, storage), a period selector (**Today / 7 days / Month**), and a time-series chart for whichever metric card you select.

This page is deliberately **billing-free**: it never charges, blocks, or implies a hard cap. Soft plan limits (the "used / limit / %" progress bars) only appear when a Nubi Cloud plan tier configures them; on self-host everything shows as *unlimited*. Plans, the wallet, and invoices live on the Nubi Cloud-only **Billing** page.

The full metric-by-metric breakdown is in [Billing & Usage](/docs/billing-and-usage).

---

## Project — General

**Settings → Project → General** configures the **currently active project**. If you have multiple projects, a project picker in the page header lets you switch which project you're editing without leaving settings.

Everything on this page requires **write access** (owner, admin, or member). Viewers see a read-only notice and the edit controls are hidden.

### Rename a project

Edit the **Project name** field and click **Save changes**.

### Git sync

The **Git sync** card is embedded directly in project settings so all project configuration stays in one place. Use it to connect the project to a GitHub or GitLab repository and version your queries and dashboards as code. See [Git Sync](/docs/git-sync) for the full workflow.

### Deleting a project

Deleting a project permanently removes it and everything inside it — dashboards, queries, flows, connectors, and secrets. This cannot be undone.

The danger zone shows a precise impact breakdown (e.g. "3 dashboards, 12 queries, 2 flows") so you know exactly what will be removed.

1. Click **Delete project**.
2. Review the impact list in the confirmation dialog and type the project's **exact name**.
3. Confirm. Nubi deletes the project and switches you to a remaining one.

---

## Who can do what — quick reference

| Action | owner | admin | member | viewer |
|---|:---:|:---:|:---:|:---:|
| Edit own profile | ✓ | ✓ | ✓ | ✓ |
| Rename org / set branding | ✓ | ✓ | — | — |
| Invite / remove members, change roles | ✓ | ✓ | — | — |
| Grant the **owner** role | ✓ | — | — | — |
| Delete the organization | ✓ | ✓ | — | — |
| Rename project / configure Git / delete project | ✓ | ✓ | ✓ | — |
| Manage embed JWT issuers (Security) | ✓ | ✓ | ✓ | — |
| Connect / edit / delete integrations | ✓ | ✓ | ✓ | — |
| Send a test message on an integration | ✓ | ✓ | ✓ | ✓ |
| View usage metrics | ✓ | ✓ | ✓ | ✓ |
| Add / delete secrets | ✓ | ✓ | ✓ | — |
| View dashboards, queries, flows | ✓ | ✓ | ✓ | ✓ |

The last owner of an organization can never be demoted or removed — promote someone else to owner first.

---

## Related

- [Embedding](/docs/embedding) — full embed flow: minting JWTs, RLS policies, SDK
- [Notifications & Integrations](/docs/notifications-and-integrations) — what the connected channels deliver
- [Secrets](/docs/secrets) — encrypted credentials for flow tasks
- [Git Sync](/docs/git-sync) — version dashboards and queries as code
- [Billing & Usage](/docs/billing-and-usage) — usage metering (open-core) and billing (Nubi Cloud only)
