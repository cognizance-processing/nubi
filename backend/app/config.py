"""Application configuration loaded from environment variables via pydantic-settings."""

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Minimum acceptable JWT secret length (bytes).  HS256 keys should be at least
# as long as the hash output (32 bytes = 256 bits) per RFC 7518 §3.2.
_JWT_SECRET_MIN_BYTES = 32

# Env file lives at the REPO ROOT (shared by Vite + backend). Select which one
# via ENV_FILE (e.g. .env, .env.dev, .env.main); defaults to <root>/.env.
# A relative ENV_FILE is resolved against the repo root. Real process-env vars
# always take precedence over the file, so tests/containers stay authoritative.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = os.getenv("ENV_FILE", ".env")
_ENV_FILE_PATH = _ENV_FILE if os.path.isabs(_ENV_FILE) else str(_REPO_ROOT / _ENV_FILE)

# Also export the env file into os.environ (real env always wins). Several
# subsystems read os.getenv directly rather than Settings — notably the
# S3/MinIO parquet machinery (S3_ENDPOINT_URL / S3_ACCESS_KEY / S3_SECRET_KEY
# in demo_bundle.py, connectors/duckdb_conn.py) — so keys
# defined only in .env must land in the process environment too.
try:
    from dotenv import load_dotenv

    load_dotenv(_ENV_FILE_PATH, override=False)
except ImportError:  # pragma: no cover — python-dotenv ships with pydantic-settings
    pass


class Settings(BaseSettings):
    """All runtime configuration read from environment variables.

    Required variables must be present; optional ones have defaults.
    No secret values are ever logged or exposed in error responses.
    """

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE_PATH,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",  # the shared root env file also holds VITE_* keys
    )

    # ── Database ────────────────────────────────────────────────────────────
    DATABASE_URL: str  # postgres://user:pass@host/db?sslmode=require

    # ── JWT ─────────────────────────────────────────────────────────────────
    JWT_SECRET: str
    JWT_ACCESS_TTL_MIN: int = 15  # access token lifetime in minutes
    # Seconds a worker may reuse an auth answer (token not revoked, user row,
    # org membership/role) across requests. Bounds how long a logout, member
    # removal or role change made on ANOTHER worker can lag; the worker that
    # made the change drops its own copy at once. 0 disables the cache.
    AUTH_CACHE_TTL_SECONDS: float = 30.0

    @field_validator("JWT_SECRET")
    @classmethod
    def _jwt_secret_length(cls, value: str) -> str:
        """Reject secrets shorter than 32 bytes (256 bits) per RFC 7518 §3.2."""
        if len(value.encode()) < _JWT_SECRET_MIN_BYTES:
            raise ValueError(
                f"JWT_SECRET must be at least {_JWT_SECRET_MIN_BYTES} bytes "
                f"(got {len(value.encode())} bytes).  "
                "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return value

    # ── Google OAuth (OPTIONAL) ──────────────────────────────────────────────
    # All three empty ⇒ Google sign-in is disabled: the backend refuses the
    # /auth/google/* routes and advertises google_oauth=false so the SPA hides
    # the "Continue with Google" button. This lets both OSS and cloud deploy
    # with email/password only, no Google project required.
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = ""

    @property
    def google_oauth_enabled(self) -> bool:
        """True only when the full Google OAuth triple is configured."""
        return bool(
            self.GOOGLE_CLIENT_ID
            and self.GOOGLE_CLIENT_SECRET
            and self.GOOGLE_REDIRECT_URI
        )

    # ── Application URLs ─────────────────────────────────────────────────────
    FRONTEND_URL: str
    # Public origin of THIS API (e.g. "https://api.example.com"), as remote
    # clients reach it. It is the OAuth issuer and the MCP resource identifier
    # that claude.ai / ChatGPT connect to, so it must be stable and match what
    # users paste. Unset → derived from the request (fine for single-box
    # setups; set it whenever a proxy rewrites the host or scheme).
    PUBLIC_API_URL: str = ""

    # ── Superuser / seed admin ───────────────────────────────────────────────
    # The bootstrap admin account created by the DB reset/seed flow. Set these
    # in the root env file. Optional defaults so existing env still validates.
    SUPERUSER_EMAIL: str = "admin@nubi.dev"
    # No default: a known password on a privileged account is a standing
    # credential. The seed script refuses to run without one.
    SUPERUSER_PASSWORD: str = ""
    SUPERUSER_NAME: str = "Nubi Admin"

    # Comma-separated string in env (e.g. "http://a.com,http://b.com").
    # Kept as a plain str so pydantic-settings does NOT attempt to JSON-decode it
    # (it pre-parses complex/List fields from env before validators run, which
    # crashes on a non-JSON value). Read the parsed list via ``cors_origins``.
    CORS_ORIGINS: str = ""

    # ── Cookie / Security ────────────────────────────────────────────────────
    COOKIE_SECURE: bool = True  # set False only in local dev (non-HTTPS)

    # ── Runtime environment ──────────────────────────────────────────────────
    ENV: str = "production"  # e.g. "development", "test", "production"

    # ── RLS policy cardinality cap ───────────────────────────────────────────
    # Hard ceiling on the number of values a single RLS policy may resolve to —
    # applied to both an explicit IN-list policy AND the output of hierarchy
    # expansion. When the count exceeds this cap the planner FAILS CLOSED
    # (AppError "rls_policy_too_large", 400) rather than silently truncating
    # (which would widen access) or executing an unbounded IN list (which would
    # be a DoS / pathological-plan risk). Configurable so large-tenant
    # deployments can raise it deliberately.
    NUBI_RLS_MAX_POLICY_VALUES: int = 5000

    # ── Jobs scheduler ───────────────────────────────────────────────────────
    # Set JOBS_SCHEDULER_ENABLED=true to activate the background tick that runs
    # due jobs on the interval below.  Defaults to False so tests and normal dev
    # runs do not spawn a background task inadvertently.
    JOBS_SCHEDULER_ENABLED: bool = False
    JOBS_SCHEDULER_INTERVAL_S: int = 30  # seconds between scheduler ticks

    # ── Flows worker ─────────────────────────────────────────────────────────
    # Set FLOWS_WORKER_ENABLED=true to activate the background tick that
    # materializes due scheduled flows and drains ready task_runs on the
    # interval below.  Defaults to False so tests and normal dev runs do not
    # spawn a background task inadvertently.  POST /flows/{id}/run executes
    # synchronously regardless of this setting.
    FLOWS_WORKER_ENABLED: bool = False
    FLOWS_WORKER_INTERVAL_S: int = 5  # seconds between flow-worker ticks

    # The flows engine is the single home for scheduled automation.  This is
    # the canonical switch for the background flow worker.  When left unset it
    # inherits its value from the (legacy) jobs scheduler / flows-worker flags
    # so a single environment variable can turn on all scheduled automation.
    FLOWS_SCHEDULER_ENABLED: bool | None = None

    # ── Flows tick (external scheduler / cron) ───────────────────────────────
    # Shared secret for the internal POST /flows/tick endpoint.  An external
    # scheduler (e.g. a cron machine or scheduled job) calls /flows/tick with
    # the header ``X-Nubi-Tick-Secret: <FLOWS_TICK_SECRET>`` so the engine
    # advances without an always-on worker — needed on platforms that throttle
    # CPU outside requests or scale to zero.
    # When empty the /flows/tick endpoint is disabled (returns 503).  This is
    # NOT a user JWT — it gates the internal scheduler webhook only.
    FLOWS_TICK_SECRET: str = ""

    # ── Flows materialization target (incremental / full models) ─────────────
    # Base URI under which materialized flow models are written, env-namespaced
    # as ``<base>/<env>/<target>.parquet``.  Use an object-storage URI in prod
    # (e.g. ``s3://my-bucket/flows`` on any S3-compatible store such as
    # Cloudflare R2) so targets survive stateless/ephemeral containers.  When empty, incremental.py falls back to a local path
    # (``<backend>/seed_data/materialized``) — fine for local dev only.
    FLOWS_MATERIALIZE_BASE_URI: str = ""

    @field_validator("FLOWS_SCHEDULER_ENABLED", mode="before")
    @classmethod
    def _coerce_flows_scheduler_enabled(cls, value: object) -> object:
        """Treat empty strings as 'unset' so the default-inheritance kicks in."""
        if value is None or value == "":
            return None
        return value

    # ── UNSAFE public/CDN static exports (Mode 3b) ───────────────────────────
    # Deployment-wide kill switch for the UNSAFE public/CDN static export
    # (POST /boards/{id}/export/public).  A public export produces a NO-AUTH,
    # NO-EXPIRY static HTML artifact that anyone with the URL can open; the data
    # is frozen with the exporter's RLS view and exposed to ANYONE.  OFF by
    # default — must be explicitly enabled AND the org must additionally hold the
    # ``public_exports`` feature gate (see app.features) for an export to run.
    # This setting alone never enables exports; it is a global safety interlock.
    ALLOW_UNSAFE_PUBLIC_EXPORTS: bool = False

    # ── Kernel security ──────────────────────────────────────────────────────
    # Allow the local subprocess kernel in non-production environments (dev/test).
    # In production, set KERNEL_LOCAL_ENABLED=false and configure a sandboxed
    # remote runner (E2B).  The default is True so that local development
    # works out of the box without any extra configuration.
    KERNEL_LOCAL_ENABLED: bool = True

    # ── Remote kernel provider ────────────────────────────────────────────────
    # Set KERNEL_REMOTE_PROVIDER to 'e2b' to enable remote sandbox execution.
    # When a remote provider is configured (provider name + API key present),
    # it is used in ALL environments including production.
    #
    # E2B (primary, fully tested):
    #   KERNEL_REMOTE_PROVIDER=e2b
    #   E2B_API_KEY=e2b-...
    #   pip install e2b-code-interpreter
    #
    # NOTE: 'modal' is an internal forward-compat stub only — the ModalRunner
    # implementation always raises 503.  Do NOT set KERNEL_REMOTE_PROVIDER=modal
    # in production; use 'e2b' instead.  The Modal env vars below are retained
    # as placeholders for when a full Modal implementation lands.
    KERNEL_REMOTE_PROVIDER: str = ""   # '' | 'e2b'  ('modal' is a stub — not for production use)
    E2B_API_KEY: str = ""              # E2B API key (e2b-code-interpreter)
    # Optional E2B sandbox template id/name.  When empty the E2B *base* image is
    # used (numpy/pandas/pyarrow only).  Set this to the custom Nubi attribution
    # template (built from backend/app/compute/e2b/) to make the BYO-model
    # attribution stack — shap, scikit-learn, onnxruntime, xgboost — available
    # inside the sandbox.  See docs/compute-kernel-attribution-runner.md.
    E2B_TEMPLATE: str = ""             # E2B sandbox template id/name (built from backend/app/compute/e2b/)
    MODAL_TOKEN_ID: str = ""           # Modal token ID (reserved — modal stub not yet implemented)
    MODAL_TOKEN_SECRET: str = ""       # Modal token secret (reserved — modal stub not yet implemented)

    # ── Connector secret encryption ──────────────────────────────────────────
    # AES-256-GCM application-layer encryption for connector credentials.
    # The DB stores only ciphertext + nonce + key_version; the master key lives
    # exclusively in the application environment, NEVER in the database.
    #
    # Simple form (single active key):
    #   CONNECTOR_SECRET_KEY=<base64-encoded 32 bytes>
    #   CONNECTOR_SECRET_KEY_VERSION=1  (default)
    #
    # Extended form (multi-key rotation):
    #   CONNECTOR_SECRET_KEYS='{"1":"<b64>","2":"<b64>"}' — overrides simple form;
    #   the highest numeric version is treated as the current encryption key.
    CONNECTOR_SECRET_KEY: str = ""
    CONNECTOR_SECRET_KEY_VERSION: int = 1
    CONNECTOR_SECRET_KEYS: str = ""  # JSON map of version->b64key; overrides above when set

    # Query-cache encryption at rest.  When a base64-encoded 32-byte key is set,
    # cached result bytes (in-process LRU + Redis) are AES-256-GCM encrypted
    # before storage and decrypted on read, with the per-tenant scoped cache key
    # bound into the AAD so ciphertext can never be replayed across tenants.
    # Empty ⇒ cache stored as-is (default).
    NUBI_CACHE_ENCRYPTION_KEY: str = ""

    # ── Host-supplied MCP tools in streaming chat (Nubi as MCP CLIENT) ───────
    # POST /chat/stream may carry ``mcp_servers`` — MCP endpoints hosted by the
    # embedding application whose tools Nubi's agentic loop discovers and calls
    # (in addition to Nubi's own built-in tools).  Nubi makes OUTBOUND HTTP calls
    # to these host-supplied URLs, so both flags below are security-relevant.
    #
    # NUBI_CHAT_MCP_ENABLED — master switch.  When False, any ``mcp_servers`` on
    #   a chat request are ignored entirely (built-in tools only).  Default True.
    #
    # NUBI_MCP_ALLOW_PRIVATE_HOSTS — SSRF escape hatch.  When False (default) the
    #   MCP client rejects any server URL that resolves to a private / loopback /
    #   link-local / reserved address, so a host cannot turn Nubi into an
    #   internal-network proxy.  Set True ONLY for self-hosted/dev deployments
    #   that legitimately point at localhost or RFC1918 MCP servers.  Link-local
    #   and cloud-metadata addresses are ALWAYS blocked regardless of this flag.
    NUBI_CHAT_MCP_ENABLED: bool = True
    NUBI_MCP_ALLOW_PRIVATE_HOSTS: bool = False

    # ── Flow-run alerts (Prefect-style) ──────────────────────────────────────
    # Org-level default for which flow-run terminal states fire an outbound
    # alert when a flow does not declare its own ``alerts`` block.  Comma-
    # separated states, e.g. "failed,success" or "failed,timed_out".  When
    # empty (default) only flows with an explicit ``spec.alerts``/``config.alerts``
    # block notify — so existing deployments stay silent until opted in.
    FLOW_ALERTS_DEFAULT_ON: str = ""

    # ── Email alert channel ──────────────────────────────────────────────────
    # Optional.  Set ALERT_EMAIL_RECIPIENT to receive alert emails.
    # Sent through the outbound SMTP settings below (purpose "alert"); with no
    # SMTP_HOST it falls back to the NullSender (no real delivery).
    ALERT_EMAIL_RECIPIENT: str = ""     # Address to send alert emails to

    # ── Outbound SMTP (invoices, report emails, password resets) ─────────────
    # Optional.  When SMTP_HOST is set the billing module sends invoice PDFs via
    # SMTP; otherwise it falls back to the NullSender (no real delivery — useful
    # in tests / local dev / OSS builds with no mail server).
    SMTP_HOST: str = ""                 # e.g. "smtp.sendgrid.net" / "email-smtp.eu-west-1.amazonaws.com"
    SMTP_PORT: int = 587                # 587 (STARTTLS) or 465 (implicit TLS)
    SMTP_USERNAME: str = ""             # SMTP auth username (e.g. "apikey" for SendGrid)
    SMTP_PASSWORD: str = ""             # SMTP auth password / API key
    SMTP_USE_TLS: bool = True           # STARTTLS on port 587
    SMTP_TLS_VERIFY: bool = True        # verify the server certificate; false only for a self-signed relay
    SMTP_FROM: str = ""                 # From address; defaults to BILLING_EMAIL when empty
    # Which kinds of email may really be sent, comma-separated: password_reset,
    # report, invoice, org_invite, alert. Empty (the default) sends all of them; anything not
    # listed gets the NullSender. "password_reset" sends reset links only.
    EMAIL_ALLOWED_PURPOSES: str = ""

    # ── Business / billing entity (invoices + VAT) ───────────────────────────
    # These appear on generated invoice PDFs.  VAT is charged ONLY when
    # COMPANY_VAT_NUMBER is set (non-empty): if you are not VAT-registered,
    # leave it blank and no VAT line is added to invoices.
    COMPANY_NAME: str = "Nubi"                       # legal trading name on invoices
    COMPANY_LEGAL_NAME: str = ""                     # registered legal name (defaults to COMPANY_NAME)
    COMPANY_REG_NUMBER: str = ""                     # company registration number
    COMPANY_VAT_NUMBER: str = ""                     # VAT/tax number — empty ⇒ no VAT charged
    COMPANY_VAT_RATE: float = 0.15                   # VAT rate (0.15 = 15%, SA standard rate)
    COMPANY_ADDRESS: str = ""                        # multi-line address (use \n for line breaks)
    COMPANY_EMAIL: str = "billing@nubi.io"           # billing contact email shown on invoices
    COMPANY_WEBSITE: str = "https://nubi.io"         # website shown on invoices
    BILLING_EMAIL: str = "billing@nubi.io"           # From / reply-to address for invoice emails
    INVOICE_NUMBER_PREFIX: str = "NUBI"              # invoice number prefix, e.g. NUBI-2026-000123
    INVOICE_CURRENCY: str = "ZAR"                    # billing currency (we collect in ZAR via Paystack)

    # ── IP geolocation (login analytics) ─────────────────────────────────────
    # Optional ipinfo.io token (free tier works) used to lazily geolocate the
    # IPs recorded in login_events.  When empty, no external lookups happen —
    # login analytics still work, locations just stay null.  Results are cached
    # in the ip_geo table; private/loopback IPs are never looked up.
    IPINFO_TOKEN: str = ""

    # ── Remote git push (M20-B) ──────────────────────────────────────────────
    # All optional — existing deployments continue to work with no changes.
    #
    # GitHub App (GIT_REMOTE_PROVIDER=github_app):
    #   GITHUB_APP_ID=<numeric app id>
    #   GITHUB_APP_PRIVATE_KEY=<PEM-encoded RSA private key>
    #   GITHUB_APP_INSTALLATION_ID=<installation id>
    #
    # GitLab token (GIT_REMOTE_PROVIDER=gitlab):
    #   GITLAB_TOKEN=<personal or project access token>
    #   GITLAB_HOST=gitlab.com  (override for self-hosted)
    #
    # No push / local only (default):
    #   GIT_REMOTE_PROVIDER=none  (or unset)
    GIT_REMOTE_PROVIDER: str = ""          # '' | 'none' | 'github_app' | 'gitlab'
    GITHUB_APP_ID: str = ""                # GitHub App numeric ID (as string)
    GITHUB_APP_PRIVATE_KEY: str = ""       # PEM RSA private key for the App
    GITHUB_APP_INSTALLATION_ID: str = ""   # Installation ID for the target org
    GITLAB_TOKEN: str = ""                 # GitLab access token
    GITLAB_HOST: str = "gitlab.com"        # GitLab host (override for self-hosted)

    # ── LLM providers (LiteLLM multi-provider — app/ai/provider.py) ──────────
    # LiteLLMProvider is the PRIMARY completion path: one SDK fronts Anthropic /
    # OpenAI / Gemini via "provider/model" strings, with built-in per-model
    # pricing (litellm.completion_cost) feeding the token-passthrough billing
    # in app/ee/billing/token_billing.py. Set the vendor key(s) below for
    # whichever provider(s) you want the operator-level default to use; org-level
    # BYO keys (paid tiers only) are stored separately — see
    # app/ee/billing/org_ai_keys.py. All empty ⇒ NullProvider (no network calls).
    ANTHROPIC_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    # Explicit provider selection: '' (auto-detect) | 'litellm' | 'anthropic' |
    # 'openai' | 'gemini'. See app.ai.provider.get_provider() for the full
    # resolution order.
    LLM_PROVIDER: str = ""
    # Comma-separated list of provider ids this deployment exposes via
    # GET /ai/providers and allows BYO keys for (app/routes/ai.py,
    # app/ee/billing/org_ai_keys.py). Providers outside this list are neither
    # advertised nor accepted as a BYO key target, even if the operator has
    # configured a vendor key for them above.
    NUBI_AI_ENABLED_PROVIDERS: str = "anthropic,openai,gemini"
    # Markup percentage applied on top of the raw litellm.completion_cost when
    # charging a metered (non-BYO) AI call's token overage from the org's
    # usage wallet. usd_marked_up = usd_cost * (1 + NUBI_TOKEN_MARKUP_PCT/100).
    NUBI_TOKEN_MARKUP_PCT: float = 7.5

    @property
    def ai_enabled_providers(self) -> List[str]:
        """``NUBI_AI_ENABLED_PROVIDERS`` parsed into a list of provider ids."""
        return [p.strip().lower() for p in self.NUBI_AI_ENABLED_PROVIDERS.split(",") if p.strip()]

    @model_validator(mode="after")
    def _resolve_flows_scheduler_enabled(self) -> "Settings":
        """Inherit the flows-scheduler switch from the legacy flags when unset.

        Precedence when FLOWS_SCHEDULER_ENABLED is not explicitly set:
        FLOWS_WORKER_ENABLED (legacy alias) → JOBS_SCHEDULER_ENABLED.
        """
        if self.FLOWS_SCHEDULER_ENABLED is None:
            self.FLOWS_SCHEDULER_ENABLED = bool(
                self.FLOWS_WORKER_ENABLED or self.JOBS_SCHEDULER_ENABLED
            )
        return self

    @property
    def cors_origins(self) -> List[str]:
        """CORS_ORIGINS parsed into a list of origins (comma-separated)."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance.

    Using lru_cache means environment variables are read once at first call
    and the same object is returned on every subsequent call.  Call
    ``get_settings.cache_clear()`` in tests to reset.
    """
    return Settings()  # type: ignore[call-arg]


def assert_production_secrets(settings: "Settings") -> None:
    """Refuse to start a production deployment with a signing secret that is a
    documented placeholder, a value from the public test suite, or obviously
    not random.  Called once when the application is created.
    """
    if str(getattr(settings, "ENV", "")).lower() != "production":
        return
    secret = settings.JWT_SECRET
    lowered = secret.lower()
    markers = (
        "replace-me", "replace_me", "changeme", "change-me", "change_me",
        "your-secret", "your_secret", "example", "placeholder", "test-jwt-secret",
        "secret-key", "dev-secret", "insecure",
    )
    if any(m in lowered for m in markers) or len(set(secret)) < 8:
        raise RuntimeError(
            "JWT_SECRET is a placeholder or not random. Generate one with: "
            "python -c \"import secrets; print(secrets.token_hex(32))\""
        )
