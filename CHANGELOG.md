# Changelog

All notable, host-visible changes to Nubi are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/); this project tracks capability
state in [CAPABILITIES.md](./CAPABILITIES.md).

Conventions:
- Group entries under **Added / Changed / Fixed / Security / Deprecated / Removed**.
- Every PR that changes a host-visible capability adds an entry here under
  `[Unreleased]` and updates the matching row in [CAPABILITIES.md](./CAPABILITIES.md).
- On release, stamp `[Unreleased]` with a version + date.

## [Unreleased]

### Added

- **Chart palette presets.** Charts get a **Theme palette** dropdown (Display
  section): **App theme** (unchanged default) or **Palette 1** to **Palette 16**,
  stored as `config.palettePreset`. A custom palette with at least one valid
  colour still wins, then the preset, then the app theme. It applies to every chart that draws from the
  series palette (bar, pie, line, scatter and so on), and the setting is kept
  when you switch chart type. Five types have no dropdown and ignore a saved
  preset, where it would only partly apply: waterfall and candlestick (up/down
  colours mean gain/loss), gauge (own arc colours and theme bands), heatmap
  (value colour ramp) and map (two-colour low/high scale).
  Server-rendered exports use the same preset and custom colours, and now honour
  **Colour by category** on single-series bars. With **App theme**, PDF and
  thumbnail colours may still differ slightly from the app, as before. Box
  plots now fill with a light tint of the first palette colour in both the app
  and exports. Some presets include very light colours (for example in
  Palettes 1, 7 and 10) that show up poorly on light backgrounds and in exports.
- **Donut hole size.** Donut charts get a **Hole size** slider (Display section)
  stored as `config.donutHolePercent`: the hole's diameter as a percentage of the
  ring, 0 to 95, on the same scale as ApexCharts `plotOptions.pie.donut.size`.
  Unset keeps the current ring. Server-rendered (static) exports follow the same
  setting.
- **Self-service password reset.** **Forgot password?** on the sign-in page now
  works: it emails a single-use link (30 minutes, at most three usable at a time)
  that opens a page to choose a new password. New endpoints
  `POST /auth/forgot-password` and `POST /auth/reset-password`. A reset signs the
  account out everywhere and revokes its API keys and connected apps; bridge
  tokens and tunnels are not touched. Accounts that sign in with Google and have
  no password get no link. Needs `SMTP_HOST` (and `SMTP_FROM`). **Apply
  migrations 0034 and 0035 before starting the new API.**
- **Email allow-list.** `EMAIL_ALLOWED_PURPOSES` limits which kinds of email an
  environment really sends: `password_reset`, `report`, `invoice` and `org_invite`,
  comma-separated. Empty, the default, sends all of them as before. With
  `password_reset` alone, reset links go out but report runs, report flow steps
  and invoices send nothing.
- **Org invite emails.** Inviting a teammate (or re-inviting after expiry) now emails
  the accept link (`{FRONTEND_URL}/invite/{token}`) in the background, as email
  purpose `org_invite`. `POST /orgs/{id}/invites` returns `email_queued`: true
  when a send was queued with a real mail transport, which does not confirm
  delivery. Settings → Members says whether an email went out or the link must
  be shared by hand. **Hosted environments that set
  `EMAIL_ALLOWED_PURPOSES=password_reset` must add `org_invite` to send invites.**
- **Invite email limits.** Invite emails are capped: one per address per org
  every `NUBI_INVITE_EMAIL_COOLDOWN_MINUTES` (10), and per hour
  `NUBI_RATELIMIT_INVITE_EMAILS_PER_INVITER_HOUR` (20) per inviter and
  `NUBI_RATELIMIT_INVITE_EMAILS_PER_ORG_HOUR` (50) per org. Over a cap the invite
  is still created but no email is sent;
  `POST /orgs/{id}/invites` returns `email_queued: false` with
  `email_skipped: "cooldown"` or `"limit"` (`"off"` when email is off for
  invites), and Settings → Members says to copy the link. The caps use the
  rate limiter (Redis when configured) and apply only while
  `NUBI_RATELIMIT_ENABLED` is on; keep it on in hosted environments.
- **No duplicate invites.** `POST /orgs/{id}/invites` now returns 409
  `already_invited` for an address that already has an unexpired pending
  invite, instead of silently replacing its link (which broke the link already
  sent). Use that invite's Send email again or Copy link, or revoke it first to
  change the role. Expired pending invites are still refreshed in place (new
  link, 14 more days), which is what **Resend** does. Settings → Members warns
  before submitting when the address is already invited or already a member.
- **Send an invite email again.** `POST /orgs/{id}/invites/{inviteId}/send-email`
  (owner or admin) emails a pending, unexpired invite's current link again,
  without changing its token or expiry, and returns `email_queued` /
  `email_skipped` under the usual invite email limits. Settings → Members adds
  **Send email again** next to **Copy link**. Invite emails now state the real
  expiry date instead of "within 14 days".
- **Invite link endpoint.** `GET /orgs/{id}/invites/{inviteId}/link` (owner or
  admin) returns a pending invite's current link token without changing it.
- **HTML transactional email.** Password-reset and org-invite emails are now
  sent as multipart HTML + plain text: a branded card with the Nubi logo
  (attached inline, so it does not depend on a public URL) and a button, plus
  the same plain-text body as before for clients that do not show HTML. Invites
  now read "as an admin" / "as a member". Nubi Cloud invoice emails (amount due
  and paid receipt) use the same card: a summary of the totals, a note that
  the PDF is attached and a **View billing** button to `{FRONTEND_URL}/billing`.
  The PDF attachment, subjects and plain-text body are unchanged. Scheduled
  report jobs and `report_send` flow steps use the same card too: a "Your
  report is ready" heading, the job's body text (escaped, line breaks kept), a
  note naming the `report.csv` / `report.pdf` attachment and an **Open
  dashboard** button to `{FRONTEND_URL}/d/{board_id}`. Their subject,
  attachment and any job-set body are unchanged; a report with no body now
  says `Here is your scheduled Nubi report for "<board name>".` in both the
  plain-text and HTML parts instead of sending a blank plain-text part. If the
  HTML cannot be built,
  invoice and report emails still go out as plain text with the attachment.
- **Alert emails use the HTML card and are really sent.** Flow-run alerts
  (flows with alerts turned on, plus direct `notify_alert` callers), sent to
  `ALERT_EMAIL_RECIPIENT` and the org's email integration, are now multipart HTML + plain text: a heading such as
  "Flow run failed", the name, status, run ID and org, the error (escaped,
  first 500 characters) and an **Open flows** button to `{FRONTEND_URL}/flows`.
  The subject is now `[Nubi Alert] <kind> <status>: <name>` (for example
  `[Nubi Alert] Flow run failed: My Flow`), and the plain-text part and the
  `alert.txt` attachment are a matching plain summary (headline, name, status,
  run ID, org, error and the flows link) instead of the chat-style text with
  emoji codes and `*bold*`. A `chart.png` is still attached when given. If the
  HTML cannot be built the alert still goes out as plain text. Alert emails were previously always handed to the
  no-op `NullSender`; they now use the SMTP settings with the new `alert`
  purpose, so a deployment with `SMTP_HOST` and an alert recipient starts
  receiving them. List purposes in `EMAIL_ALLOWED_PURPOSES` without `alert`
  to keep them off. Flow-run alerts also reach the org's email integration
  again (the run's org was not passed when resolving channels, so they went
  nowhere). An address set both as `ALERT_EMAIL_RECIPIENT` and on the org's
  email integration gets one email per alert, not two. Watch and
  `notify_event` emails are unchanged.
- **Gauge arc colours.** The chart inspector's gauge settings gain an **Arc
  gradient** toggle with **Start** / **End** colours (low→high), or a single
  **Arc color** when off, plus an **Arc ends** control (Auto / Flat / Round).
  Stored as optional `widget.config` keys (`gaugeArcGradient`,
  `gaugeArcStart`, `gaugeArcEnd`, `gaugeArcColor`, `gaugeArcCaps`) and
  honoured by both needle and ring styles in-app, in embeds and in static
  exports. Unset keys keep the existing look.
- **LiteLLM multi-provider AI + token-passthrough billing.** `LiteLLMProvider`
  is now the primary completion path for Anthropic/OpenAI/Gemini (`litellm`
  is a real dependency, not optional) — every metered call is priced via
  `litellm.completion_cost` and billed in real time: `usd_marked_up = usd_cost
  * (1 + NUBI_TOKEN_MARKUP_PCT/100)`, charged from the org's usage wallet only
  for tokens beyond the tier's free monthly allowance
  (`TierLimits.max_ai_tokens_per_month` — the new active AI billing dimension,
  replacing the flat per-call `ai_calls` overage rate). Orgs on any paid tier
  can bring their own vendor API key (`POST`/`DELETE /ai/keys`, AES-256-GCM
  encrypted at rest) — BYO calls are never charged from the wallet.
  `GET /ai/providers` exposes enabled providers/models + the caller's BYO
  status. New env vars: `NUBI_AI_ENABLED_PROVIDERS`, `NUBI_TOKEN_MARKUP_PCT`.
- **Query-driven image widgets.** An `image` widget with `props.source: 'query'`
  reads its URL from a query cell (`query_id` or a provider binding,
  `encoding.value` column, `props.row`, default 0). A row past the end of the
  result shows no image (never another row's), in the app and in exports.
  Image `src` is allowlisted: only `http(s)` URLs and stored
  `/api/v1/images/{id}` paths render; anything else (including `data:`,
  `javascript:` and other relative paths such as `/logo.png`) shows
  "Invalid image URL", and exports draw a placeholder.
- **Query-driven text widgets.** A `text` widget with `props.source: 'query'`
  shows one query cell as plain text (`query_id` or a provider binding,
  `encoding.value` column, `props.row`, default 0), wrapped in optional
  `props.prefix` / `props.suffix`. Markdown `content` is only required in
  static mode. Same row rule as image: a row past the end shows "No value at
  this row" in the app and empty text in exports, never another row's value.
- **Dashboard breadcrumb widget.** New `breadcrumb` widget type: clickable drill
  path over dashboard variables with append or hierarchical trail modes,
  optional clear-downstream when changing a level, full vs current trail
  display, and optional context chips from a query's first row. Editor
  configuration for drill path, trail mode, context columns, and display.

### Removed

- **Data-lineage feature (dependency DAG + column-level SQL lineage).** Cut as
  a second-tier governance feature to stay focused. Removed the
  `backend/app/lineage/` package (`extract_lineage`, `LineageGraph`,
  `DependencyDAG`, `resolve_metric_lineage`, `resolve_column_lineage`), all
  `/lineage/*` routes, `GET /metrics/{id}/lineage`, the orphaned
  lineage-driven flow auto-rebuild hook (`on_materialized_model_complete`,
  never wired into the live completion path), the `list_lineage` MCP tool
  (14 tools now, down from 15), the `<nubi-lineage>` embed widget, and the
  `/lineage` docs + page. The AI grounding catalog and notebook
  auto-dependency inference — which used the lineage SQL-parsing utility
  internally — now use a relocated, neutrally-named
  `app/queries/sql_table_columns.py` and `app/queries/query_graph.py`, so
  those host features are unaffected.

### Changed

- **Custom palette on single-series charts.** In the app, single-series bar,
  line/area, scatter/bubble, boxplot and fan charts, and the ring gauge, now draw
  in a widget's own **Custom palette** (first colour) instead of always using
  the theme accent. Server-rendered exports already did this, so a saved widget
  with a custom palette can change colour in the app to match its export.
- **Export and thumbnail cache.** Stored renders now also refresh when the
  palette presets or the renderer's colour helpers change.
- **SMTP certificates are verified.** Outbound email (reports, invoices, password
  resets) now checks the mail server's TLS certificate. For a relay with a
  self-signed certificate set `SMTP_TLS_VERIFY=false`.
- **Exported donuts match the live chart.** Server-rendered (static export) donuts used
  a thinner, smaller ring than the dashboard (40%/65% radii); they now use the
  same 48%/72% ring.

### Security

- **Access tokens end with the password.** An access token issued before the
  account's password was reset (or cleared by a first Google sign-in) is refused.
  Requests that change something check the database; reads on other API workers
  can lag by up to `AUTH_CACHE_TTL_SECONDS`.
- **Sign-in, session refresh, API-key creation and connected-app approval are
  serialised with a password reset**, so none can leave behind a session, key or
  grant the reset did not revoke.

### Fixed

- **Dual-axis line/area with one custom colour.** When `config.palette` has a
  single entry, the second Y-axis series no longer reuses that colour; it uses
  the theme's second series colour so Y and Y2 stay distinct.
- **Invalid custom palette in the live app.** Values in **Custom palette** that
  are not safe colours no longer block a **Theme palette** preset in the
  dashboard (matching export behaviour).
- **Server-side render entry.** The SSR script now still runs when the repo is
  reached through a symlinked or junctioned path, instead of exiting with no
  output (blank exports and thumbnails).
- **Horizontal bar charts export horizontally.** A bar chart with
  **Orientation: horizontal** drew vertical bars in PDF/SVG exports and
  thumbnails; it now matches the dashboard (categories down the side), for
  plain, colour-by-category and grouped bars. Legacy `hbar` widgets render
  through the same path and now honour `encoding.color` too.
- **Donut/pie centre label now sits in the middle of the ring** (it was slightly
  high, by an amount that varied with tile height). It stays centred at any hole size.
- **Invite Copy link after refresh.** Settings → Members → **Copy link** now
  copies the invite's existing link instead of quietly making a new one (which
  broke any link already shared). If the browser blocks the clipboard, the link
  is shown to copy by hand instead of an error.
- **Expired invites.** Pending invites past their 14 days are marked **Expired**
  (with the date) in Settings → Members, and **Resend** replaces **Copy link**:
  it re-invites the same address and role with a fresh 14-day link and email
  (subject to the invite email limits).
- **Readable gauge scale labels.** A needle gauge's arc numbers no longer show
  raw floats such as `16.6666666667` when the tick count doesn't divide the
  range evenly. They are rounded to suit the tick spacing, or follow a new
  **Scale value format** setting (`config.yAxis.format`). On a gauge, Percent
  treats a 0–100 scale as already out of 100.
- **Gauge style switch.** Switching a dashboard gauge from **Ring** back to
  **Needle** no longer leaves a full-circle ring with no needle or axis labels
  until a page refresh. The two styles now redraw from scratch when switched,
  and the needle spells out its own angles, pointer, ticks and labels. Clicking
  **Reset to theme** after setting an arc colour also restores the default
  needle colour right away.
- **Gauge exports match the app.** The static-export renderer
  (`scripts/render/echarts-ssr.mjs`) now reads a gauge's scale from
  `config.yAxis.min/max` (then legacy `props.min/max`, `config.min/max`,
  0..100), the same order the in-app renderer uses, instead of guessing
  `value × 1.5`. The default needle also draws the same three theme bands.
- **Postgres connector Test and queries.** `PostgresConnector` (also used for
  Redshift, CockroachDB and Cloud SQL) now imports `adbc_driver_postgresql.dbapi`
  explicitly — the connector Test and every query failed with "module
  'adbc_driver_postgresql' has no attribute 'dbapi'". `execute_stream` now
  iterates the `RecordBatchReader` that `fetch_record_batch()` returns instead
  of treating it as a single batch.

## [0.6.2] - 2026-07-09

### Removed

- **Dead notification config.** Removed the orphaned `SLACK_*`, `WHATSAPP_*`,
  `CHAT_DEFAULT_ORG_ID`, and `CHAT_ORG_BINDINGS` settings (0 readers after the
  0.6.0 notify→email-only cut). Email is Nubi's one outbound channel; the host
  owns any chat-platform integrations.

### Changed

- **Faster boards: load what is on screen, remember recent results.** On the
  board view, tables, charts, pivots and KPI/metric tiles now wait until they
  are within ~600px of the screen before they mount and run their query
  (filters, text, images and the editor canvas are unchanged). Successful
  widget results and filter option lists are remembered in the browser for 10
  minutes, keyed by user, workspace, query, params, filters, limit and the
  board refresh tick, so returning to a tab is instant; identical in-flight
  requests share one call. Failed results are never kept; saving a query and
  logging out clear the memory; the query editor never uses it. Whole-board
  PNG/PDF export loads every deferred widget first.
- Doc/comment consistency pass so alert-delivery descriptions across
  `notify`, `chat`, `flows`, and `ai/watch` reflect the email-only reality.

## [0.6.1] - 2026-07-09

### Added

- **AI calls in the pricing calculator.** The interactive calculator now models
  all three metered dimensions — added an AI/LLM-calls slider with per-tier
  included quotas (mirroring the backend tier catalogue) and R5/call overage.

### Fixed

- **Kernel-subprocess hang.** `run_sandboxed` drained pipes with an unbounded
  `communicate()` after a timeout-kill; a grandchild that escaped the process
  group could hold the pipe open and block indefinitely (once wedging the whole
  test run for 51 min). The post-kill drain is now bounded (escalate → abandon),
  and a global per-test `timeout` (`backend/pytest.ini`) guarantees no test can
  ever hang CI again.

## [0.6.0] - 2026-07-09

### Removed

Four features are cut from this release. Each was a net-additive surface with
real maintenance cost that didn't earn its keep for a small embedded-BI team;
in every case the removal narrows Nubi back toward its core wedge (governed
data + dashboards) rather than a general-purpose app platform.

- **Writeback.** The governed connector/dashboard writeback engine
  (`POST /flows/writeback[/preview]`, approval gates, `ActionWidget`) is gone.
  Flows can still write computed output to a connector via the existing
  `connector_write` task — what's gone is the interactive, approval-gated
  "write a decision back to the source from a dashboard" primitive. A host
  that wants a review/approve step drives it itself, off the `flow_completed` /
  `watch_breach` webhooks.
- **Canvas (the standalone resource).** The freeform HTML authoring product
  (`CanvasDoc`, the `/canvases` resource, `/c/:id` public viewer, `/ai/canvas`
  generate/edit) is gone — consolidated onto **Dashboards**, which already
  render freeform HTML via the `HtmlWidget` widget type. "Canvas" as a
  *dashboard-rendering* term (the DAG canvas view in Flows, the grid canvas in
  the dashboard editor) is unaffected — only the standalone Canvas resource is
  removed.
- **Predictive / SHAP explainability.** Metric root-cause decomposition, the
  `ExplainDrawer`, and the `nubi-explain` embed widget are gone. Nubi does not
  do data-science attribution over a host's own ML models — this was
  documented as out-of-scope in [CAPABILITIES.md](./CAPABILITIES.md) even
  before removal, and now the code matches. The generic, domain-agnostic
  bring-your-own-model attribution runner on the sandboxed compute kernel is
  unaffected — see [compute-kernel-attribution-runner](docs/compute-kernel-attribution-runner.md).
- **Notify channels (Slack / WhatsApp / Microsoft Teams / Google Chat).** The
  chat-ops integrations and inbound chat gateway are gone. **Email** is now the
  one outbound notify channel Nubi ships (scheduled reports + alerts), backed
  by a per-org connected integration, an in-app notification feed, and Web
  Push. The `org_integrations.kind` check constraint is now `CHECK (kind IN
  ('email'))` (migration `0027_notifications_email_only.sql`); embedding hosts
  that want Slack/Teams/etc. own that integration themselves off Nubi's
  outbound webhooks. See [Notifications & Integrations](docs/notifications-and-integrations.md).

Docs updated across `docs/`, `README.md`, and `CAPABILITIES.md` to remove
references to all four; existing `[Unreleased]` entries below predate this
removal pass and are otherwise unaffected.

---

## [Unreleased]

### Security

- **Chat cost-DoS limits.** Three independent guards now protect all chat and
  AI endpoints (`/chat/stream`, `/ai/chat`, `/ai/chat/stream`, `/ai/ask`,
  `/ai/dashboard`, `/ai/sql`) from runaway LLM spend and resource exhaustion:
  1. **Rate limit** — a dedicated `chat` rate-limit class
     (`NUBI_RATELIMIT_CHAT_RPM`, default 20 rpm, burst 1.5×, Redis-backed)
     returns `HTTP 429 + Retry-After` when the cap is hit. Separate from the
     existing `query` and `auth` buckets.
  2. **Aggregate per-turn token budget** — the dashboard-editor chat loop
     (`app/chat/llm.py`) and the AI agent loop (`app/ai/agent.py`) now track
     cumulative token usage across all steps in a turn and stop cleanly when
     `NUBI_CHAT_TURN_TOKEN_BUDGET` (default 16 000) is reached, emitting a
     `{"type": "error", "message": "Turn token budget … reached"}` SSE event
     on the streaming path or a synthesised reply on the non-streaming path.
  3. **Per-turn timeout** — SSE generators for `/chat/stream` and
     `/ai/chat/stream` are wrapped with `asyncio.wait_for`; on expiry a clean
     `{"type": "error", "message": "Turn timeout …"}` SSE event is emitted and
     the stream closes. The non-streaming `/ai/chat` returns `HTTP 504` with
     `{"error": {"code": "turn_timeout"}}`. Default `NUBI_CHAT_TURN_TIMEOUT_S`
     = 90 s.
  The NullProvider offline path is unaffected by the token budget (no real LLM
  spend). Existing step cap (`_MAX_STEPS=6`/`max_steps=8`) and per-call token
  cap (`_MAX_TOKENS=4096`) are preserved as inner guards.

### Added
- **`drift_sweep` scheduled job + audit backstop middleware.** Two
  guaranteed-coverage additions: (1) a `kind: "drift_sweep"` job (`POST
  /api/v1/jobs`) that re-checks every observed dataset's schema on a cron —
  the guaranteed-cadence sibling to the existing fire-and-forget,
  query-triggered drift detection — emitting the same `SCHEMA_DRIFT` webhook
  events; org-scoped, best-effort per dataset. (2) `AuditMiddleware`
  (`app/middleware/audit.py`), registered unconditionally in `create_app()`,
  which records every successful (2xx) mutating `/api/v1/*` request to the
  audit log even when the route has no explicit `record_audit()` call site —
  deduplicated against explicit calls via `request.state.audit_logged`, same
  POPIA-safe metadata-only contract, fail-open.
  See [data-health § Nightly drift sweep](docs/data-health.md#nightly-drift-sweep-guaranteed-cadence)
  and [observability § Guaranteed mutation coverage](docs/observability.md#guaranteed-mutation-coverage-the-audit-backstop-middleware).

- **Bytes-scanned billing (replaces the warehouse CU multiplier).** EE billing
  now meters actual bytes scanned by DuckDB (`kind="query_scan"` usage events)
  at `R83/TiB` with the first `1 TiB/org/month` free, instead of applying a 4×
  compute-unit multiplier to warehouse (heavy-query pool) queries.
  `WAREHOUSE_CU_MULTIPLIER` is now `1` (retained as a no-op skeleton for the
  `NUBI_CU_MULTIPLIER` env var) — warehouse queries are billed identically to
  standard queries via the shared bytes-scanned meter, so "warehouse vs.
  standard" no longer appears as a separate invoice line.
  See [billing-and-usage § What we meter](docs/billing-and-usage.md#metered)
  and [billing-model § Metered Dimensions](docs/billing-model.md#metered-dimensions).

- **`http_call` flow task.** Flows can now POST (or GET/PUT/PATCH/DELETE) to any
  external HTTP endpoint from inside a flow run. Config: `url`, `method`,
  `headers`, `body` (JSON, supports `{{ params }}`), `timeout_s`, and `auth`
  (kinds: `bearer` / `header` / `basic`, all via an org secret-ref). Security:
  SSRF-guarded via DNS-rebinding-safe IP-pinning; optional org-level
  `http_call_allowed_hosts` allowlist in `runtime_config`. Fails the run on
  non-2xx. Response capped at 2 KB in the run record.
  See [flows § http_call](docs/flows.md#http_call-outbound-http-requests).

- **`assert` data-quality flow task.** A new `assert` task kind runs
  data-quality expectations against a table or query result and fails the run
  on any violation — the flows equivalent of a SQLMesh audit. Supported
  expectations: `row_count` (min/max/exact), `not_null` (per column),
  `unique` (single column or composite key), `custom_sql` (zero-row mode or
  scalar-boolean mode; `{{ target }}` placeholder). Runs through the same
  planner path as query cells, honouring RLS. Result payload names every
  failing expectation and its actual value.
  See [flows § assert](docs/flows.md#assert-data-quality-expectations).

- **Native GCS connector.** The `duckdb_storage` connector now handles
  `gs://` URIs via DuckDB's native `TYPE gcs` secret — no S3-compat
  `storage.googleapis.com` workaround required. Credential modes: HMAC key
  pair (`gcs_access_key_id` / `gcs_secret`) or Application Default Credentials
  (ADC) when both keys are empty, suitable for GCE/GKE Workload Identity. The
  connection is hardened identically to the S3 path: local FS access blocked,
  config frozen after secret registration.
  See [connectors § GCS](docs/connectors.md#native-google-cloud-storage-gcs-connector).

- **Column profiling (`GET /datasets/{id}/profile`).** New endpoint returns
  per-column statistics in a single DuckDB pass: `null_rate` (fraction of
  NULLs), `distinct_count` (HyperLogLog approximate), `min` / `max` (cast to
  string), and `type` (DuckDB type string). Default sample cap: 100 000 rows
  (override via `?sample_rows=N` or `NUBI_PROFILE_SAMPLE_ROWS`). Works across
  local, S3, and GCS-backed datasets — credentials resolved from the dataset's
  connector config.
  See [connectors § Column profiling](docs/connectors.md#column-profiling).

- **Cross-model column lineage (`resolve_column_lineage`).** The lineage DAG
  now supports column-level provenance tracing across model layers.
  `resolve_column_lineage(dag, node_id, column, max_hops)` walks upstream
  following `SELECT col AS alias` renames at each hop, falls back to
  table-level edges for `SELECT *` layers (marked `select_star: true`), and
  has a cycle guard + depth ceiling (max 20 hops). Used internally by the
  auto-rebuild hook and the lineage panel.
  See [lineage § Cross-model column lineage](docs/lineage.md#cross-model-column-lineage).

- **Lineage-driven auto-rebuild (`runtime_config.auto_rebuild_downstream`).**
  Opt-in flag on a flow spec: when set to `true`, a successful run
  automatically enqueues all downstream dependent flows in the same org
  (lineage DAG traversal, up to 20 hops). Guards: org-scoped, cycle-safe
  (`_visited` set), storm-safe debounce, fan-out cap, success-only, best-effort
  (never fails the upstream run).
  See [lineage § Lineage-driven auto-rebuild](docs/lineage.md#lineage-driven-auto-rebuild).

- **Per-org rate limiting + embed token exemption.** The rate-limit middleware
  now keys token buckets on the **verified org** from the JWT (HS256
  first-party or RS256/ES256 embed), not on IP alone. A forged `org` claim
  triggers a verification failure and falls back to IP-keyed limiting. Verified
  embed tokens (`kind: "embed"`) are fully exempt from the per-org query bucket
  on metric and registered-query read paths (`POST /metrics/{id}/query|sql`
  and `POST /query`/`/query/*`) so cockpit dashboards can fire tile queries
  concurrently without hitting the cap. First-party tokens on those paths remain
  subject to the per-org bucket.
  See [embedding § Rate limiting](docs/embedding.md#rate-limiting-and-embed-exemption).

- **Watches as code via `nubi apply`.** `watches/*.yaml` files in a bundle
  directory are now registered by `nubi apply` (`POST /api/v1/apply`) alongside
  metrics, dashboards, queries, and flows. The operation is idempotent (stable
  key: org-scoped slug of `name`) and best-effort per-resource (one failing
  watch does not abort the rest). Schema: `name` (required), `metric_id`
  (required), a `threshold`, `comparison`, or `change` rule (required),
  optional `config` block, and optional `labels` map.
  See [files-as-code § Watches as code](docs/files-as-code.md#d2-watches-as-code).
- **`watch_breach` labels passthrough.** The `watch_breach` webhook payload
  now includes a `labels` field — an arbitrary host-supplied key-value map
  declared per watch and passed through verbatim in `emit_watch_breach`. Labels
  are stored in `watches.config.labels` (JSONB) and are never interpreted by
  the server. Use them to correlate breach events with your own domain objects
  (e.g. `{"category_id": "..."}`) without a secondary API call.
  See [observability § labels](docs/observability.md#watch_breach-labels-passthrough).
- **Scope-resolution endpoint — `GET /auth/scope`.** Resolves the caller's
  effective RLS scope from the **verified token only** (first-party AND embed
  tokens): returns raw `policies`, hierarchy-expanded + grant-merged
  `effective_policies` (`{dimension: [values]}`), `scope`, `org`, and an
  `expanded` flag. Org-scoped and fail-closed (returns narrower raw policies on
  any resolution error — never widens).
- **Access-grants store — `/access-grants`.** Wires the existing `access_grants`
  table (migration 0022) to org-scoped CRUD: `GET` (list for a subject), `POST`
  (create), `DELETE /{id}`. Writes are gated to owner/admin; cross-org ids return
  404 (not 403). Non-expired grants for the caller's subject are merged into
  `GET /auth/scope`'s `effective_policies` (token policies ∪ stored grants).
  Optional companion to host-minted token claims (`app/access/grants_store.py`).
- **Metric spec version history + revert.** Every metric create or update
  snapshots the spec as an immutable version. New routes:
  `GET /metrics/{id}/versions` (list, newest first),
  `GET /metrics/{id}/versions/{v}` (full spec at that version),
  `POST /metrics/{id}/revert/{v}` (restore + record as new version; requires
  `author:metric`). Mirrors the flow versioning pattern. Migration:
  `0023_metric_spec_versions.sql`.
- **Schema-drift detection.** Column-level schema change detection for all
  observed datasets: added, removed, and type-changed columns are detected
  automatically after each query execution (best-effort, fire-and-forget — never
  blocks the query path). Read surfaces: `GET /health/drift` (org-level, with
  optional `?dataset_key=` filter) and `GET /health/drift/{dataset_key}`
  (per-dataset history + current snapshot). Emits a `SCHEMA_DRIFT` outbound
  webhook event on every detected change. First observation stores a baseline
  snapshot with no events. Migration `0024_schema_drift.sql`.
- **Unified action audit-log.** Org-scoped `audit_log` table (migration
  `0025_audit_log.sql`) records metadata-only entries for every mutation:
  create/update/delete on boards, queries, datastores, widgets, canvases,
  connectors, MCP servers, and secrets. A central `record_audit()` writer
  (`app/audit.py`) is fire-and-forget — a DB write failure never breaks the
  mutation path. Read API: `GET /audit` (paginated; filter by
  `resource_type`/`action`/`actor`/`since`/`until`) and
  `GET /audit/{resource_type}/{resource_id}` — both gated to owner/admin
  (approver role); unauthenticated 401, non-approver 403; cross-org isolation
  enforced (org_id always from the verified token). POPIA-safe: `summary` holds
  metadata only — no row data, SQL literals, PII, or credentials.
- **MCP — full integration.** Nubi as an MCP server (`POST /mcp`, JSON-RPC
  `initialize`/`tools/list`/`tools/call`, ~14 built-in tools) **and** a per-org
  external MCP server registry (`/mcp/servers` CRUD) so an embedding host can
  register its own domain action tools (e.g. `create-task`, `launch-campaign`).
  Host tools are discovered and called inside the agent/chat loop, namespaced as
  `serverName.toolName`. Outbound calls are SSRF-guarded with DNS-rebind pinning;
  auth secrets are AES-256-GCM encrypted at rest and never returned by read APIs.
- **Data health.** Freshness registry (`GET /health/freshness`,
  `/health/freshness/{key}`), weighted health score (`/health/score`), estate
  graph (`/health/estate`). Freshness is populated by a flow-success listener;
  reads work via embed and first-party tokens.
- **Lineage.** Dependency DAG (`GET /lineage/dag`, `/lineage/dag/{node}`) and
  metric lineage (`GET /metrics/{id}/lineage`).
- **Transformation.** Flow spec version history + revert
  (`/flows/{id}/versions`, `/flows/{id}/revert/{v}`), backfill
  (`POST /flows/{id}/backfill`), environment list, and SQL transpilation across
  19 dialects (`POST /transpile`).
- **Governance.** Range (`gte/gt/lte/lt`) and list (`IN`) RLS predicate shapes
  alongside scalar equality, plus hierarchical parent→child policy expansion —
  now **auto-applied in the live `/query` and `/metrics/{id}/query` paths**
  (org-scoped, fail-closed, zero-cost when no hierarchy is configured). All
  passable via embed-token `policies` claims.
- **Embed kit.** Two new web components — `<nubi-lineage>` (dependency DAG) and
  `<nubi-health>` (score gauge + freshness). Now 9 components total.
- **App.** First-party SPA gains top-level **Overview** (workspace stats + data
  health) and **Workqueue** (attention inbox) pages; `/explore` dogfoods the
  embed components live against the session token.
- **Audit/reproducibility.** Flow-run `params_snapshot` (plus `code_version`,
  `seed`) is now returned by `GET /flows/runs/{id}` and `GET /flows/{id}/runs`.
- **Docs & tracking.** `docs/mcp.md`, `docs/lineage.md`, `docs/data-health.md`,
  `docs/transformation.md`, `docs/governance.md`; new endpoints documented in
  `docs/api-reference.md`; this `CHANGELOG.md` and `CAPABILITIES.md`.

### Changed
- First-party access tokens now encode the granted `scope` claim explicitly
  (previously applied only as a verify-time default) so client-side scope gating
  in the embed components reflects real authoring scopes. Signature and effective
  server-side scope are unchanged.
- Demo seed now provisions representative `dataset_freshness` rows so the Overview
  health panel and `<nubi-health>` show real signals out of the box.

### Fixed
- `POST /mcp/servers` with an `auth_token` returned an opaque **500** when the
  secret-encryption key was unconfigured; it now returns a clear **503**
  (`secret_encryption_unconfigured`).
- `<nubi-lineage>` / `<nubi-health>` no longer hang on a "Loading…" spinner with
  no backend — they render sample data (or a clean error) with a bounded fetch.
- `<nubi-lineage>` graph no longer clips nodes; it fits/scrolls within its
  container with type-coloured nodes.

### Security
- **RLS policy cardinality cap.** New setting `NUBI_RLS_MAX_POLICY_VALUES`
  (default 5000) caps the number of values a single RLS policy may resolve to —
  both an explicit IN-list and the output of hierarchy expansion. Over-cap
  policies **fail closed** with `AppError("rls_policy_too_large", 400)` rather
  than silently truncating (which would widen access) or emitting an unbounded
  IN list. Enforced in `_make_in_predicate` / `expand_rls_policies`.
- MCP outbound HTTP is pinned to the SSRF-validated resolved IP (closes a
  DNS-rebinding window); MCP `tools/call` takes scope from the verified token
  (no privilege escalation) and gates raw SQL on `author:sql`.
- Host-mode (claim-native) tokens are stripped to read-only scope, so a
  misconfigured host issuer cannot mint write/admin/raw-SQL capability.

### Notes
- All capabilities previously flagged as roadmap are now shipped (metric versioning,
  schema-drift detection, unified audit-log). Remaining 🟡 in
  [CAPABILITIES.md](./CAPABILITIES.md): flow-scoped environment *write* aliases
  (env write is available today under the `/environments` routes).

---

_Earlier history predates this changelog; see `ROADMAP.md` (build sequence
M0–M22) and git history for milestones before this file was introduced._
