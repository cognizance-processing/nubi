"""Nubi FastAPI application entry point.

Start the server with::

    uvicorn main:app --reload --host 0.0.0.0 --port 8000

Environment variables are read from a ``.env`` file (or the real environment)
via ``app.config.Settings``.  See ``app/config.py`` for the full list.

Required / notable environment variables
-----------------------------------------
NUBI_SECRETS_KEY
    Fernet key used to encrypt/decrypt named secrets at rest.
    Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    Must be set in production; if absent, any call to encrypt/decrypt raises a
    clear RuntimeError (startup itself does not fail so non-secrets features work).

FLOWS_WORKER_CONCURRENCY
    Number of concurrent task slots in the external worker process (backend/worker.py).
    Read by ``run_worker_pool`` in worker.py; not used by this process directly.
    Default: 4.

FLOWS_WORKER_INTERVAL_S
    Seconds between flow-worker ticks.  Used both by the in-process dev worker
    (when FLOWS_INPROCESS_WORKER=true) and the external worker process.
    Default: 5.  See also app/config.py.

FLOWS_INPROCESS_WORKER
    Set to ``true`` to run the task-execution worker inside this API process
    (convenience for local dev / single-dyno deployments).  In production set
    this to ``false`` (default) and run backend/worker.py separately so the
    heavy compute does not block request handling.
    When false the lifespan still starts the scheduler (flow_tick: schedule +
    reap) so scheduled flows are materialised — but task execution is done
    exclusively by the external worker pool.

FLOWS_SCHEDULER_ENABLED
    Master switch for the in-process scheduler tick (schedule + reap pass of
    flow_tick).  Defaults to inheriting FLOWS_WORKER_ENABLED or
    JOBS_SCHEDULER_ENABLED (see app/config.py for precedence rules).

EE / Commercial environment variables (optional — OSS build works without them)
---------------------------------------------------------------------------------
NUBI_LICENSE_KEY
    License key that activates EE features (billing, paid_tiers, SSO, etc.).
    When absent or invalid, the EE loader returns False silently and all
    commercial features remain disabled (open-source defaults apply).
    Contact sales@nubi.dev for a key.  Format: JWT issued by Nubi license server.
    Read by: backend/app/ee/licensing/license.py → get_license().

PAYSTACK_SECRET_KEY
    Paystack secret key (sk_live_… or sk_test_…) used by the EE billing module
    to charge ZAR-denominated subscriptions.  Never read by OSS core code.
    Read lazily by: backend/app/ee/billing/ at first billing call.
    Optional even within EE — billing features degrade gracefully when absent.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import FileResponse

from app.config import get_settings
from app.static_assets import LargeAssetStaticFiles
from app.db import close_db, fetchrow, init_db
from app.errors import register_handlers
from app.middleware.audit import register_audit_middleware
from app.middleware.latency import register_latency
from app.middleware.ratelimit import register_ratelimit
from app.routes import api_router

# Import auth routes so they register themselves on api_router at import time.
import app.routes.auth  # noqa: F401, E402

# Register asset-serving + PATCH /auth/me from the assets package.
# Must be imported after auth so the /auth prefix group is already present.
from app.assets.routes import router as _assets_router  # noqa: E402

api_router.include_router(_assets_router)

# Import query route so it registers itself on api_router at import time.
import app.routes.query  # noqa: F401, E402

# Import insights route so it registers itself on api_router at import time.
import app.routes.insights  # noqa: F401, E402

# Import preagg route so it registers itself on api_router at import time.
import app.routes.preagg  # noqa: F401, E402

# Import compute route (on-demand Python kernel: E2B/Modal/local) so it registers
# itself on api_router at import time. This is the wedge's escape hatch — the
# browser Pyodide kernel handles the common case; this runs the ~10% that can't.
import app.routes.compute  # noqa: F401, E402

# Import embed route so it registers itself on api_router at import time.
import app.routes.embed  # noqa: F401, E402

# Import data-browser route (the /data/* table + row endpoints the Data page
# calls) so it self-registers on api_router. Without this import the routes are
# never mounted and /data/* falls through to the /{resource} catch-all, 404-ing
# as "Unknown resource: 'data'". Must be before resources.py's catch-all below.
import app.routes.data_browser  # noqa: F401, E402

# Import AI grounding route so it registers itself on api_router at import time.
import app.routes.ai  # noqa: F401, E402

# Import dashboards route (POST /dashboards/validate — structured spec validation
# for external AI agents) BEFORE resources so its /dashboards prefix routes are
# registered ahead of the generic /{resource} catch-all in resources.py.
import app.routes.dashboards  # noqa: F401, E402

# Import jobs route BEFORE resources so the /jobs prefix routes are registered
# ahead of the generic /{resource} catch-all in resources.py.
import app.routes.jobs  # noqa: F401, E402

# Import flows route BEFORE resources so the /flows prefix routes are registered
# ahead of the generic /{resource} catch-all in resources.py.
import app.routes.flows  # noqa: F401, E402

# Import transpile route (pure SQL dialect transpilation, no data access) BEFORE
# resources so the /transpile prefix routes are registered ahead of the generic
# /{resource} catch-all in resources.py.
from app.routes import transpile as _transpile_routes  # noqa: F401, E402

# Import variables route BEFORE resources so the /variables prefix routes are
# registered ahead of the generic /{resource} catch-all in resources.py.
import app.routes.variables  # noqa: F401, E402

# Import git sync + chat gateway + connectors + bridges routes (prefixed) BEFORE
# resources so they register ahead of the generic /{resource} catch-all.
import app.routes.git  # noqa: F401, E402
import app.routes.chat  # noqa: F401, E402
import app.routes.connectors  # noqa: F401, E402
import app.routes.bridges  # noqa: F401, E402
import app.routes.orgs  # noqa: F401, E402

# Integrations (Slack/WhatsApp alerts + chat) — self-registers on api_router with
# its /integrations prefix; before the generic /{resource} catch-all.
import app.routes.integrations  # noqa: F401, E402

# Notifications (in-app feed) + Web Push (VAPID) — self-register on api_router
# with their /notifications and /push prefixes; before the generic catch-all.
import app.routes.notifications  # noqa: F401, E402
import app.routes.push  # noqa: F401, E402

# Import projects route BEFORE resources so the /projects prefix routes are
# registered ahead of the generic /{resource} catch-all in resources.py.
import app.routes.projects  # noqa: F401, E402

# Portability (YAML export/import) — self-registers on api_router; before the catch-all.
import app.routes.portability  # noqa: F401, E402

# Project bundle export/import (files-as-code F-3/F-4) — self-registers on
# api_router (prepended) so the literal /projects/{id}/export|import paths win
# over the generic /{resource} catch-all. Imported after portability so it can
# reuse upsert_envelope + _is_connector_row.
import app.routes.projects_bundle  # noqa: F401, E402

# Declarative resource-bundle apply (files-as-code provisioning) — self-registers
# on api_router; the /apply path is prepended so it wins over the /{resource}
# catch-all.  Imported after portability so it can reuse upsert_envelope.
import app.routes.apply  # noqa: F401, E402

# Secrets (org-scoped named secret management) — self-registers on api_router
# with its /secrets prefix; before the generic /{resource} catch-all.
# Depends on NUBI_SECRETS_KEY being set in the environment (see module docstring).
from app.routes.secrets import router as secrets_router  # noqa: E402

api_router.include_router(secrets_router)

# Features (open-core feature-flag endpoint) — returns the list of enabled
# commercial/registered feature names so the frontend can gate paid-tier UI.
# Sits next to the secrets router; before the generic /{resource} catch-all.
from app.routes.features import router as features_router  # noqa: E402

api_router.include_router(features_router)

# Shell bootstrap (orgs + projects + environments + features in one response).
from app.routes.bootstrap import router as bootstrap_router  # noqa: E402

api_router.include_router(bootstrap_router)

# Dev-only transactional email previews (404 when ENV=production). Temporary.
from app.routes.email_previews import router as email_previews_router  # noqa: E402

api_router.include_router(email_previews_router)

# Query authoring tools (validate / complete / schema) — standalone router,
# included explicitly. Registered before the /{resource} catch-all.
from app.routes.query_tools import router as query_tools_router  # noqa: E402
from app.routes.export_share import router as export_share_router  # noqa: E402

api_router.include_router(query_tools_router)
api_router.include_router(export_share_router)

# Import snapshot route (frozen DuckDB sidecar create/refresh + frozen viewer).
# Self-registers on api_router; before the /{resource} catch-all in resources.py.
import app.routes.snapshot  # noqa: F401, E402

# Import JWT issuers route (org-scoped CRUD for embed JWKS configs) BEFORE
# resources so the /security prefix routes are registered ahead of the generic
# /{resource} catch-all in resources.py.
import app.routes.jwt_issuers  # noqa: F401, E402

# Import outbound webhooks route (org-scoped CRUD for the event-sink) BEFORE
# resources so the /webhooks prefix routes are registered ahead of the generic
# /{resource} catch-all in resources.py.
import app.webhooks.router  # noqa: F401, E402

# Import super-admin routes (/admin/*, gated by require_superadmin) BEFORE
# resources so the /admin prefix routes are registered ahead of the generic
# /{resource} catch-all in resources.py.
import app.routes.admin  # noqa: F401, E402

# Import access-grants routes (/access-grants) — org-scoped governance store
# feeding GET /auth/scope. Registered before the generic /{resource} catch-all.
import app.routes.access_grants  # noqa: F401, E402

# Import environments + versions routes (/projects/{id}/environments,
# /environments/*, /versions/*) BEFORE resources so they register ahead of the
# generic /{resource} catch-all in resources.py.
import app.routes.environments  # noqa: F401, E402

# Import metrics route (semantic layer) so it registers itself on api_router at
# import time — BEFORE resources so /metrics/{id} lands ahead of the generic
# /{resource} catch-all in resources.py.
import app.routes.metrics  # noqa: F401, E402

# Import watches route (monitored metric thresholds → AI-explained alerts) so it
# registers itself on api_router at import time — BEFORE resources so /watches/{id}
# lands ahead of the generic /{resource} catch-all in resources.py.
import app.routes.watches  # noqa: F401, E402

# Import cache-admin route (/cache/stats, /cache/invalidate) BEFORE resources so
# its /cache prefix routes are registered ahead of the generic /{resource}
# catch-all in resources.py.
from app.routes.cache import router as cache_router  # noqa: E402

api_router.include_router(cache_router)

# Import ops route (/ops/stats, /ops/health — in-process observability) BEFORE
# resources so its /ops prefix routes are registered ahead of the generic
# /{resource} catch-all in resources.py. Distinct from /metrics (semantic layer).
from app.routes.ops import router as ops_router  # noqa: E402

api_router.include_router(ops_router)

# Import usage route (/usage, /usage/series — open-core usage metering view)
# BEFORE resources so its /usage prefix routes are registered ahead of the
# generic /{resource} catch-all in resources.py. Reads the core usage_events
# table; billing stays in EE. Self-registers on api_router at import time.
import app.routes.usage  # noqa: F401, E402

# Import demo-parquet serving route (D2: browser-side demo compute) BEFORE
# resources so the /demo-parquet/* prefix routes register ahead of the generic
# /{resource} and /{resource}/{id} catch-alls in resources.py.
# No auth on the file/manifest endpoints; query-map endpoint requires read scope.
import app.routes.demo_parquet  # noqa: F401, E402

# Import data-health route (GET /health/freshness, /health/score, /health/estate)
# BEFORE resources so the /health prefix routes are registered ahead of the
# generic /{resource} catch-all in resources.py.
import app.routes.health  # noqa: F401, E402

# Import schema-drift route (GET /health/drift, /health/drift/{dataset_key})
# BEFORE resources so the /health/drift prefix routes are registered ahead of
# the generic /{resource} catch-all in resources.py.
import app.routes.drift  # noqa: F401, E402

# Import MCP route (registry CRUD + Nubi-as-MCP-server endpoint) BEFORE
# resources so the /mcp prefix routes register ahead of the generic
# /{resource} catch-all in resources.py.
import app.routes.mcp  # noqa: F401, E402

# OAuth authorization server for remote MCP clients (claude.ai, ChatGPT).
# Same reason for the early import: /oauth must beat the /{resource} catch-all.
from app.routes.oauth import wellknown_router as _oauth_wellknown_router  # noqa: E402

# Import unified audit-log route (GET /audit, GET /audit/{type}/{id}) BEFORE
# resources so the /audit prefix routes register ahead of the generic
# /{resource} catch-all in resources.py.  Auth-gated: owner/admin only.
import app.routes.audit  # noqa: F401, E402

# Import dashboard-image serving route (GET /images/{image_id}) BEFORE
# resources so it registers ahead of the generic GET /{resource}/{id}
# catch-all in resources.py (same reason as mcp/audit above — "images" is
# not a registered resource, so an import-order mistake here would shadow
# every image request with a 404 "Unknown resource: 'images'").
import app.routes.images  # noqa: F401, E402

# Import resources route so it registers itself on api_router at import time.
import app.routes.resources  # noqa: F401, E402


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage application lifecycle resources.

    On startup: open the asyncpg connection pool; optionally start the
    background job scheduler (if ``JOBS_SCHEDULER_ENABLED=true``) and the
    flows scheduler tick (if ``FLOWS_SCHEDULER_ENABLED=true``).

    Worker architecture
    -------------------
    Task *execution* (run_one_ready_task / run_worker_pool) runs in a SEPARATE
    process — ``backend/worker.py`` — to avoid blocking request handling with
    heavy compute.  This process only runs the *scheduler* pass of flow_tick
    (schedule due flows, advance readiness, reap timed-out tasks) which is fast
    and I/O-light.

    For local dev or single-dyno deployments set ``FLOWS_INPROCESS_WORKER=true``
    to also run task execution inside this process (identical to the old
    behaviour).  In production leave it unset / ``false`` and run worker.py
    separately.

    On shutdown: stop all background tasks, then drain and close the pool.
    """
    # A production deployment never starts on a placeholder signing secret.
    from app.config import assert_production_secrets  # noqa: PLC0415

    assert_production_secrets(get_settings())

    from app.flows.runtime import start_flow_worker, stop_flow_worker
    from app.health.listener import register_health_listener
    from app.jobs.runtime import start_scheduler, stop_scheduler
    from app.metrics.registry import load_metrics_from_queries
    from app.queries.registry import load_persisted_queries

    await init_db()

    # Register the freshness listener so flow_success events populate the
    # dataset_freshness registry without polling.
    register_health_listener()

    # Load persisted queries (from the `queries` table) into the runtime
    # registry so that dashboard widgets referencing only a query_id execute
    # against their bound datastore.  Best-effort: never crashes startup.
    await load_persisted_queries()

    # Load metrics from queries-with-`config.metric` into the runtime metric
    # registry so the semantic layer is available from the first request. Metrics
    # are now SOURCED from queries (the `metrics` table is deprecated; migration
    # 0012 moves its rows into queries). Best-effort: never crashes startup.
    await load_metrics_from_queries()

    settings = get_settings()
    if settings.JOBS_SCHEDULER_ENABLED:
        start_scheduler(_app)

    # ── Flows scheduler (schedule + reap pass) ─────────────────────────────────
    # ``FLOWS_SCHEDULER_ENABLED`` controls whether the in-process background loop
    # runs at all.  It defaults to inheriting FLOWS_WORKER_ENABLED or
    # JOBS_SCHEDULER_ENABLED (see app/config.py).
    #
    # ``FLOWS_INPROCESS_WORKER`` additionally enables task *execution* inside
    # this process.  Default: off (false) — production deploys run worker.py.
    # When false the scheduler tick still materialises scheduled flows and reaps
    # timed-out task_runs; heavy execution is delegated to the external worker.
    #
    # Environment variable reference (full list in module docstring above):
    #   FLOWS_SCHEDULER_ENABLED   — master on/off for the scheduler tick
    #   FLOWS_INPROCESS_WORKER    — also run task execution in this process
    #   FLOWS_WORKER_INTERVAL_S   — seconds between ticks (default 5)
    #   FLOWS_WORKER_CONCURRENCY  — concurrent task slots in worker.py (default 4)
    #   NUBI_SECRETS_KEY          — Fernet key for secret encryption (required in prod)
    #
    # NOTE: start_flow_worker() gains an ``execute_tasks`` keyword once
    # WorkPoolAgent lands the parameter in runtime.py.  We detect it via
    # inspect.signature so this call is forward-compatible without crashing
    # when the param is absent in the current runtime build.
    _flows_inprocess = os.getenv("FLOWS_INPROCESS_WORKER", "false").lower() in (
        "1", "true", "yes",
    )
    if getattr(settings, "FLOWS_SCHEDULER_ENABLED", False):
        _start_kwargs: dict = {}
        import inspect  # noqa: PLC0415
        if "execute_tasks" in inspect.signature(start_flow_worker).parameters:
            _start_kwargs["execute_tasks"] = _flows_inprocess
        start_flow_worker(_app, **_start_kwargs)

        # ── Auto-preagg scheduled flow ─────────────────────────────────────────
        # Register the preagg_refresh flow for the system/default org so the
        # suggest → materialize pass runs on schedule via the flows work-pool.
        # This is an OSS core feature; no EE code involved.
        #
        # The flow is idempotent (first-write-wins): calling ensure_preagg_flow
        # on every startup is safe — it returns the existing flow if already
        # registered.
        #
        # PREAGG_SCHEDULE   — cron expression (default "0 * * * *", hourly)
        # PREAGG_MIN_HITS   — minimum query-log frequency to trigger rollup (default 3)
        # PREAGG_ORG_ID     — org_id for the system-wide preagg flow.
        #                     Defaults to the nil UUID sentinel (SYSTEM_UUID).
        #                     Override with a real org UUID to scope to a tenant.
        try:
            from app.preagg import SYSTEM_UUID, ensure_preagg_flow  # noqa: PLC0415

            _preagg_org_id = os.getenv("PREAGG_ORG_ID", SYSTEM_UUID)
            _preagg_schedule = os.getenv("PREAGG_SCHEDULE", "0 * * * *")
            _preagg_min_hits = int(os.getenv("PREAGG_MIN_HITS", "3"))

            await ensure_preagg_flow(
                org_id=_preagg_org_id,
                created_by=SYSTEM_UUID,
                schedule=_preagg_schedule,
                min_hits=_preagg_min_hits,
            )
        except Exception as _preagg_exc:  # noqa: BLE001
            # Never crash core startup because of preagg registration failure.
            import logging  # noqa: PLC0415
            logging.getLogger(__name__).warning(
                "preagg scheduled-flow registration failed (non-fatal): %s", _preagg_exc
            )

        # EE startup tasks that need a live DB pool (e.g. the daily FX-refresh
        # scheduled flow).  Core never imports EE business logic — only this
        # guarded hook, which no-ops when the ee/ tree is absent.  Runs AFTER
        # init_db() so the asyncpg pool is live.
        try:
            from app.ee import ee_startup  # noqa: PLC0415

            await ee_startup()
        except Exception as _ee_exc:  # noqa: BLE001
            import logging  # noqa: PLC0415
            logging.getLogger(__name__).warning(
                "EE startup tasks failed (non-fatal): %s", _ee_exc
            )

    # Re-warm stored board thumbnails in the background. A renderer change
    # invalidates every stored picture at once (its fingerprint is in the key),
    # so without this the first gallery visit after a deploy pays a cold render
    # per card. Delayed so it doesn't compete with startup traffic.
    # NUBI_THUMBNAIL_BACKFILL=false turns it off.
    _thumb_backfill: asyncio.Task | None = None
    if os.getenv("NUBI_THUMBNAIL_BACKFILL", "true").lower() not in ("0", "false", "no"):
        async def _backfill_thumbnails() -> None:
            from app.repos.provider import get_repo  # noqa: PLC0415
            from app.routes.export_share import backfill_board_thumbnails  # noqa: PLC0415

            await asyncio.sleep(10)
            try:
                await backfill_board_thumbnails(get_repo())
            except Exception as exc:  # noqa: BLE001
                import logging  # noqa: PLC0415
                logging.getLogger(__name__).info("thumbnail backfill failed (non-fatal): %s", exc)

        _thumb_backfill = asyncio.create_task(_backfill_thumbnails())

    try:
        yield
    finally:
        if _thumb_backfill is not None:
            _thumb_backfill.cancel()
        await stop_flow_worker()
        await stop_scheduler()
        await close_db()


# ---------------------------------------------------------------------------
# OpenAPI metadata (agent-readable docs)
# ---------------------------------------------------------------------------
# These two constants enrich the generated ``/openapi.json`` so external AI
# agents (and humans) can understand the Nubi authoring loop without reading
# source.  They are pure metadata — they do NOT affect routing, auth, or
# middleware.  See also
# ``docs/dashboard-spec-reference.md`` for the deeper, pasteable references.

NUBI_OPENAPI_DESCRIPTION = """\
Nubi is an embedded-analytics platform: register SQL queries against a
datastore, compose them into governed dashboards (the canonical
**DashboardSpec**), and embed those dashboards into host apps with per-tenant
row-level security (RLS).

## Authoring loop (build a dashboard as an agent)

1. **Discover** — `GET /ai/context` returns every registered query with its
   real `params` and `output_schema`, plus a `conventions` block. Bind only to
   names that appear here; never invent query ids or column names.
2. **Author** — emit a `DashboardSpec` (schema at `GET /ai/dashboard/schema`),
   or let `POST /ai/dashboard` generate one from a natural-language prompt
   (with an internal validate→repair loop).
3. **Validate** — `POST /dashboards/validate` returns structured,
   repair-oriented issues (`{valid, errors, warnings}`) with JSON `path`,
   machine `code`, and `valid_options`. It never persists. Repair and re-submit
   until `valid: true`.
4. **Estimate** — `POST /query/estimate` is a BigQuery-style dry-run: same
   auth/scope/allowlist/RLS gates as `POST /query` but never executes, caches,
   or meters. Use it to preview scan cost before running.
5. **Embed** — publish the spec onto a board and serve it read-only via
   `GET /embed/config/{dashboard_id}` using a host-signed (RS256/ES256) embed
   JWT.

## Governance model

- **Dev-authoring → human promote.** Agents author in a `dev` environment;
  promotion to higher environments is a human-gated, writer-scoped action
  (`POST /environments/promote`).
- **RLS everywhere.** Row-level policies come EXCLUSIVELY from the verified
  token (`identity.policies`) — never from the request body — and are injected
  into the SQL AST by the planner. Per-tenant policies yield per-tenant cache
  isolation.
- **Raw-SQL allowlist for embeds.** Embed-kind tokens CANNOT run arbitrary SQL;
  they must reference a server-registered `query_id` (registry SQL is used
  verbatim; `body.sql` is ignored). First-party tokens keep raw-SQL access.

See `GET /ai/dashboard/schema` for the machine-readable DashboardSpec schema.
"""

NUBI_OPENAPI_TAGS = [
    {
        "name": "ai",
        "description": (
            "Agent grounding + authoring. `GET /ai/context` (discover queries, "
            "params, output schemas, conventions), `GET /ai/dashboard/schema` "
            "(DashboardSpec JSON Schema), `POST /ai/dashboard` (generate a spec "
            "with a validate→repair loop), plus `POST /ai/ask`, `POST /ai/sql`, "
            "and the agentic `POST /ai/chat`."
        ),
    },
    {
        "name": "dashboards",
        "description": (
            "DashboardSpec operations. `POST /dashboards/validate` is the "
            "validation oracle: structured `{valid, errors, warnings}` with JSON "
            "path, machine code, and valid_options. It never persists a spec."
        ),
    },
    {
        "name": "query",
        "description": (
            "Query execution + planning. `POST /query` runs a registered query "
            "or (first-party only) raw SELECT, returning Arrow IPC with RLS "
            "applied. `POST /query/estimate` is a dry-run cost/scan estimate "
            "(same gates, no execution). `GET|POST /query/registry` manage "
            "registered queries."
        ),
    },
    {
        "name": "flows",
        "description": (
            "Data flows / notebooks — scheduled queries, blends, and cell-based "
            "pipelines. Authoring/mutation routes are writer-scoped."
        ),
    },
    {
        "name": "environments",
        "description": (
            "Environment + version governance. Checkpoint/promote resources "
            "across environments (`POST /environments/promote`, writer-scoped) "
            "with git-backed merges. The dev-authoring → human-promote boundary."
        ),
    },
    {
        "name": "auth",
        "description": (
            "Authentication. First-party HS256 access tokens carry `scope` and "
            "RLS `policies`; embed dashboards use host-signed RS256/ES256 JWTs."
        ),
    },
    {
        "name": "billing",
        "description": (
            "EE billing + metered usage (AI calls, compute units, quotas). "
            "Prices anchored in USD, charged in ZAR. Absent in OSS builds."
        ),
    },
    {
        "name": "embed",
        "description": (
            "Read-only embedding. `GET /embed/config/{dashboard_id}` returns a "
            "board descriptor (spec/html/widgets) for host pages. Embed tokens "
            "are restricted to the registered-query allowlist with per-tenant RLS."
        ),
    },
]


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application.

    Returns
    -------
    FastAPI
        Fully configured application instance.
    """
    settings = get_settings()

    application = FastAPI(
        title="Nubi API",
        version="0.1.0",
        description=NUBI_OPENAPI_DESCRIPTION,
        openapi_tags=NUBI_OPENAPI_TAGS,
        docs_url="/docs" if settings.ENV != "production" else None,
        redoc_url="/redoc" if settings.ENV != "production" else None,
        # The schema lists every route and model; it is a development aid.
        openapi_url="/openapi.json" if settings.ENV != "production" else None,
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────────────────────────────────────────
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Rate limiting ─────────────────────────────────────────────────────────
    # In-process (best-effort, per-worker) token-bucket limiting keyed by the
    # *trusted client IP* per route_class (auth, query, flow-run).
    # Configure via NUBI_RATELIMIT_* env vars (see app/middleware/ratelimit.py).
    # Health checks, embed, and asset routes are always skipped.
    # Disable globally with NUBI_RATELIMIT_ENABLED=false.
    #
    # SECURITY — trusted proxy / forwarded headers:
    #   The limiter keys on request.client.host (the real TCP peer) and never on
    #   the attacker-controlled left-most X-Forwarded-For entry.  This app runs
    #   behind the Fly proxy.  If you ever want uvicorn/Starlette to REWRITE
    #   request.client.host from X-Forwarded-For, you MUST restrict that to the
    #   trusted proxy only, e.g. launch with
    #       uvicorn --forwarded-allow-ips="<fly-proxy-cidr>"
    #   (NOT the default "*", which would let any client spoof its source IP and
    #   defeat the limiter).  We deliberately do not enable forwarded-header
    #   rewriting here so the real peer is used as-is; the authoritative limit is
    #   enforced at the edge (Fly/Cloudflare) regardless.
    register_ratelimit(application)

    # ── Request-latency observability ───────────────────────────────────────────
    # Times every (non-health/static/docs) request and records the elapsed ms
    # into the in-process latency recorder, bucketed by route class. Surfaced via
    # GET /ops/stats. Per-worker only (mirrors the rate-limiter/cache story); see
    # docs/observability.md. Best-effort — it never breaks a request.
    register_latency(application)

    # ── Audit-log backstop middleware ────────────────────────────────────────────
    # Records every successful mutating request (POST/PUT/PATCH/DELETE on
    # /api/v1/* that returns 2xx) to the audit log as a backstop — so no mutation
    # goes unaudited even if the route handler lacks an explicit record_audit call.
    # Routes that already call record_audit explicitly set
    # ``request.state.audit_logged = True`` to suppress the duplicate middleware
    # write.  Fail-open: a failed audit write NEVER breaks the response.
    register_audit_middleware(application)

    # ── Browser security headers (CSP, HSTS, nosniff, Referrer-Policy) ───────
    # The app shell's inline bootstrap script is admitted by hash, computed
    # from the built index.html (absent in tests/dev → no inline hashes).
    from app.middleware.security_headers import register_security_headers  # noqa: PLC0415

    _static_dir = os.getenv("STATIC_DIR") or str(Path(__file__).resolve().parents[1] / "dist")
    register_security_headers(
        application,
        index_html=os.path.join(_static_dir, "index.html"),
        env=settings.ENV,
    )

    # ── Per-request lookup memo ───────────────────────────────────────────────
    # One request asks "is this user in this org?" several times while it
    # resolves the org (four times for a board tile's query); each repeat was a
    # database round trip. Added last so it wraps everything above. See
    # app/request_memo.py.
    from app.request_memo import register_request_memo  # noqa: PLC0415

    register_request_memo(application)

    # ── Error handlers ────────────────────────────────────────────────────────
    register_handlers(application)

    # ── Routers ───────────────────────────────────────────────────────────────
    # Mount the shared api_router; Wave B auth routes are attached to it
    # before or after this call — order doesn't matter for inclusion.
    application.include_router(api_router, prefix="/api/v1")
    # RFC 8414 / RFC 9728 discovery documents live at the origin root.
    application.include_router(_oauth_wellknown_router)

    # ── EE loader ─────────────────────────────────────────────────────────────
    # Load the EE sub-package (licensing, billing, SSO, …) AFTER all core
    # routers are registered so that EE sub-modules can safely mount their own
    # additional routes (e.g. /ee/billing) without conflicting with core paths.
    #
    # CONTRACT (open-core invariant):
    # - Core code NEVER imports from app.ee — only load_ee() does so internally.
    # - If the ee/ tree is absent, misconfigured, or any EE dep is missing,
    #   load_ee() returns False and logs at WARNING level.  The OSS build
    #   continues with all commercial features disabled (feature_enabled returns
    #   False for 'billing' / 'paid_tiers').
    # - load_ee() mounts EE routers (e.g. /ee/billing) from inside itself; core
    #   does NOT call application.include_router for any EE router.
    #
    # Relevant env vars (EE only — OSS build ignores them):
    #   NUBI_LICENSE_KEY      — activates EE tier; see module docstring above
    #   PAYSTACK_SECRET_KEY   — EE billing integration; see module docstring above
    try:
        from app.ee import load_ee  # noqa: PLC0415

        _ee_loaded = load_ee(application)
        if not _ee_loaded:
            import logging  # noqa: PLC0415
            logging.getLogger(__name__).debug(
                "Nubi EE not loaded — running in OSS mode (commercial features disabled)"
            )
    except Exception as _ee_exc:  # noqa: BLE001
        import logging  # noqa: PLC0415
        logging.getLogger(__name__).warning(
            "Nubi EE loader raised an unexpected error (non-fatal, OSS mode): %s",
            _ee_exc,
        )

    # ── Health endpoint ───────────────────────────────────────────────────────
    @application.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        """Return service liveness and database reachability.

        Returns
        -------
        dict
            ``{"status": "ok", "db": "ok" | "error"}``
        """
        db_status = "error"
        try:
            row = await fetchrow("SELECT 1 AS ping")
            if row is not None and row["ping"] == 1:
                db_status = "ok"
        except Exception:
            # Deliberately swallow — we return "error" rather than 500.
            # Never log exception details here (could contain connection info).
            pass

        return {"status": "ok", "db": db_status}

    # ── Embed bundles (combined image) ────────────────────────────────────────
    # dist-embed/ holds the <nubi-dashboard>/<nubi-widgets> drop-in scripts
    # (vite.embed.config.js / vite.widgets.config.js). Mounted at /embed/* so
    # the documented `https://<host>/embed/nubi-dashboard.js` URLs are served
    # same-origin. Inert when the directory is absent (tests/dev).
    embed_dir = os.getenv("EMBED_STATIC_DIR") or str(
        Path(__file__).resolve().parents[1] / "dist-embed"
    )
    if os.path.isdir(embed_dir):
        application.mount("/embed", StaticFiles(directory=embed_dir), name="embed")

    # ── Static SPA (combined image) ───────────────────────────────────────────
    # When a built frontend is present (STATIC_DIR or <repo>/dist), serve it on
    # the same origin as the API. Inert when absent — so tests/dev are unaffected.
    static_dir = os.getenv("STATIC_DIR") or str(Path(__file__).resolve().parents[1] / "dist")
    if os.path.isdir(static_dir):
        assets_dir = os.path.join(static_dir, "assets")
        if os.path.isdir(assets_dir):
            application.mount("/assets", LargeAssetStaticFiles(directory=assets_dir), name="assets")

        index_html = os.path.join(static_dir, "index.html")

        static_root = os.path.realpath(static_dir)

        @application.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str) -> FileResponse:
            """Serve a real static file if it exists, else the SPA index (client
            routing). API/health/doc routes are registered earlier and take
            precedence.

            The static-file check comes FIRST so real assets under the built
            frontend — including ``/docs/screenshots/*.png`` — are served. (A
            blanket ``startswith("docs")`` guard used to 404 those.) Path
            traversal is prevented by requiring the resolved path to stay inside
            the static root.
            """
            if full_path:
                candidate = os.path.realpath(os.path.join(static_dir, full_path))
                if candidate.startswith(static_root + os.sep) and os.path.isfile(candidate):
                    return FileResponse(candidate)
            # Backend-owned prefixes never fall back to the SPA index.
            if full_path.startswith(("api/", "health", "redoc", "openapi", "embed/")):
                raise HTTPException(status_code=404, detail="Not found")
            return FileResponse(index_html)

    return application


app = create_app()
