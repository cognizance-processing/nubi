/**
 * App — root route configuration.
 *
 * Route structure:
 *
 *   PUBLIC (MainLayout — Navbar + Footer)
 *   /               → LandingPage
 *   /login          → Login
 *   /register       → Register
 *   /forgot-password → ForgotPassword
 *   /reset-password → ResetPassword
 *   /docs           → DocsPage
 *   /docs/:slug     → DocsPage
 *   /compare        → ComparePage
 *
 *   AUTHENTICATED (AppShell — sidebar + topbar + chat panel)
 *   Wrapped in WorkspaceProviders (ProtectedRoute > Org > Project > Env,
 *   shared with /d/:id) > UiProvider > RequireOrg
 *
 *   /home               → HomePage (single workspace landing page — absorbed
 *                         Overview + Workqueue; /overview and /workqueue
 *                         redirect here)
 *   /connectors         → ConnectorsPage
 *   /queries            → QueriesPage
 *   /queries/:id        → QueriesPage
 *   /dashboards         → DashboardsPage
 *   /editor             → EditorPage  (create a new board only)
 *   /editor/:id         → redirect → /d/:id/edit  (a board edits in place now)
 *   /playground         → redirect → /queries  (Playground merged into Queries)
 *   /settings           → redirect → /settings/profile  (SettingsLayout grouped sidebar)
 *   /settings/profile   → ProfileSettings   (Account)
 *   /settings/organization → OrgSettings    (Organization › General)
 *   /settings/members   → MembersSettings   (Organization › Members)
 *   /settings/security  → SecuritySettings  (Organization › Security — JWT issuers / JWKS)
 *   /settings/bridges   → BridgesSettings   (Organization › Bridges — VPC agents)
 *   /settings/usage     → UsageSettings     (Organization › Usage — metering)
 *   /settings/project   → ProjectSettings   (Project › General)
 *   /billing            → EE-only; rendered only when billing feature is enabled
 *                         and the EE module is loaded. Absent in OSS builds.
 *
 *   STANDALONE (no layout)
 *   /onboarding     → OnboardingPage (ProtectedRoute, full viewport) — forced
 *                     onboarding for authed users with zero org memberships
 *   /d/:id          → DashboardViewPage (ProtectedRoute, full viewport)
 *   /dashboard      → redirect → /home
 *   /dev/illustrations → IllustrationGallery
 *   /dev/emails     → EmailPreview (ProtectedRoute; dev only)
 *   *               → NotFound
 *
 * EE mount
 * --------
 * On startup we attempt a dynamic import of src/ee/index.js.  This fails
 * silently when the EE tree is absent (OSS build).  When it loads, it calls
 * registerEe() which fills the slot registry so EE components become available
 * without core ever statically importing src/ee.
 */

import { Suspense, createElement, lazy } from 'react'
import { Navigate, Outlet, Routes, Route, useLocation, useParams } from 'react-router-dom'
import BrandLoader from './components/ui/BrandLoader.jsx'
import { AppErrorBoundary } from './shell/ErrorBoundary.jsx'
import { AuthProvider } from './contexts/AuthContext.jsx'
import { UiProvider } from './contexts/UiContext.jsx'
import { OrgProvider, useOrg } from './contexts/OrgContext.jsx'
import { ProjectProvider } from './contexts/ProjectContext.jsx'
import { EnvProvider } from './contexts/EnvContext.jsx'

// Layouts
import MainLayout from './layouts/MainLayout.jsx'
import AppShell from './layouts/AppShell.jsx'

// Guards
import ProtectedRoute from './components/ProtectedRoute.jsx'

// Public pages
import Login from './pages/Login.jsx'
import Register from './pages/Register.jsx'
import ForgotPassword from './pages/ForgotPassword.jsx'
import ResetPassword from './pages/ResetPassword.jsx'
import OnboardingPage from './pages/OnboardingPage.jsx'
import OAuthConsentPage from './pages/OAuthConsentPage.jsx'
import OAuthReturn from './components/OAuthReturn.jsx'
import DocsPage from './pages/DocsPage.jsx'
import ComparePage from './pages/ComparePage.jsx'
import PricingPage from './pages/PricingPage.jsx'
const ReportingPage = lazy(() => import('./pages/ReportingPage.jsx'))
// The landing page is the only public route that owns its own header and a WebGL figure;
// lazy so /login, /pricing and the app routes never download its code.
const LandingPage = lazy(() => import('./pages/LandingPage.jsx'))
import LegalPage from './pages/LegalPage.jsx'
import NotFound from './pages/NotFound.jsx'

// Authed / heavy pages — lazy-loaded so their chunks (echarts, reactflow,
// duckdb-wasm, monaco, apache-arrow) stay OUT of the public landing critical
// path. Marketing routes above remain eager. All render inside the top-level
// <Suspense> boundary around <Routes>.
const DashboardViewPage = lazy(() => import('./pages/DashboardViewPage.jsx'))
const EditorPage = lazy(() => import('./pages/EditorPage.jsx'))

const HomePage = lazy(() => import('./pages/app/HomePage.jsx'))
const InviteAcceptPage = lazy(() => import('./pages/app/InviteAcceptPage.jsx'))
const ConnectorsPage = lazy(() => import('./pages/app/ConnectorsPage.jsx'))
const QueriesPage = lazy(() => import('./pages/app/QueriesPage.jsx'))
const BlendBuilder = lazy(() => import('./pages/app/BlendBuilder.jsx'))
const DashboardsPage = lazy(() => import('./pages/app/DashboardsPage.jsx'))
const FlowsPage = lazy(() => import('./pages/app/FlowsPage.jsx'))
const WatchesPage = lazy(() => import('./pages/app/WatchesPage.jsx'))
const SettingsLayout = lazy(() => import('./pages/app/settings/SettingsLayout.jsx'))
const ProfileSettings = lazy(() => import('./pages/app/settings/ProfileSettings.jsx'))
const OrgSettings = lazy(() => import('./pages/app/settings/OrgSettings.jsx'))
const MembersSettings = lazy(() => import('./pages/app/settings/MembersSettings.jsx'))
const ProjectSettings = lazy(() => import('./pages/app/settings/ProjectSettings.jsx'))
const SecuritySettings = lazy(() => import('./pages/app/settings/SecuritySettings.jsx'))
const IntegrationsSettings = lazy(() => import('./pages/app/settings/IntegrationsSettings.jsx'))
const AiProvidersSettings = lazy(() => import('./pages/app/settings/AiProvidersSettings.jsx'))
const BridgesSettings = lazy(() => import('./pages/app/settings/BridgesSettings.jsx'))
const UsageSettings = lazy(() => import('./pages/app/settings/UsageSettings.jsx'))
const McpSettings = lazy(() => import('./pages/app/settings/McpSettings.jsx'))
const ConnectionsSettings = lazy(() => import('./pages/app/settings/ConnectionsSettings.jsx'))
const AccessGrantsSettings = lazy(() => import('./pages/app/settings/AccessGrantsSettings.jsx'))
const DataExplorerPage = lazy(() => import('./pages/app/DataExplorerPage.jsx'))

// Admin portal (superadmin-only)
const AdminLayout = lazy(() => import('./pages/admin/AdminLayout.jsx'))
const AdminOverviewPage = lazy(() => import('./pages/admin/AdminOverviewPage.jsx'))
const AdminUsersPage = lazy(() => import('./pages/admin/AdminUsersPage.jsx'))
const AdminOrgsPage = lazy(() => import('./pages/admin/AdminOrgsPage.jsx'))
const AdminOrgDetailPage = lazy(() => import('./pages/admin/AdminOrgDetailPage.jsx'))
const AdminAuditPage = lazy(() => import('./pages/admin/AdminAuditPage.jsx'))

// Dev
// Dev-only: the DEV guard lets the bundler drop the import() (and the gallery chunk) from production builds.
const IllustrationGallery = import.meta.env.DEV ? lazy(() => import('./pages/dev/IllustrationGallery.jsx')) : null
const EmailPreview = import.meta.env.DEV ? lazy(() => import('./pages/dev/EmailPreview.jsx')) : null

// ---------------------------------------------------------------------------
// EE dynamic mount (open-core boundary — NO static import of src/ee)
//
// Core reads the billing page component from the slot registry at render time.
// If the EE module is absent (OSS build) or the billing feature is disabled,
// the /billing route simply renders null (effectively a 404).
// ---------------------------------------------------------------------------

import { getSlot } from './ee/registry.js'
import { useFeature } from './lib/features.js'

/**
 * Attempt to load the EE module at startup.  Failures are silent — the OSS
 * build continues normally.  When the module loads it calls registerEe() which
 * fills slots in registry.js; no further action needed here.
 */
async function _tryLoadEe() {
  try {
    const ee = await import('./ee/index.js')
    if (typeof ee.registerEe === 'function') {
      ee.registerEe()
    }
  } catch {
    // EE tree absent or failed to load — degrade silently.
  }
}

// Kick off EE load immediately (fire-and-forget; no await needed here).
_tryLoadEe()

/**
 * EeBillingSlot — renders the 'billing-page' slot component when available.
 * Rendered lazily inside a Suspense boundary so missing EE never blocks the app.
 * Returns null when EE is not loaded or billing is not enabled.
 */
function EeBillingSlot() {
  const billingEnabled = useFeature('billing')

  // Re-read the slot each render — registry.js notifies the parent EeRouteGuard
  // via onSlotRegistered, which forces a re-render when EE populates the slot.
  // Use createElement instead of JSX so the linter does not treat the slot
  // component reference as a "component created during render".
  const BillingPage = getSlot('billing-page')

  if (!billingEnabled || !BillingPage) return null
  return createElement(BillingPage)
}

// ---------------------------------------------------------------------------
// Provider wrapper for the authenticated shell
// ---------------------------------------------------------------------------

/**
 * RequireOrg — forced-onboarding guard inside the app shell.
 *
 * Reads OrgContext: while /orgs is loading it shows a full-viewport spinner
 * (no shell flash); when the fetch SUCCEEDED with zero memberships (hasNoOrgs)
 * it redirects to /onboarding. Transport errors keep the DEFAULT_ORG fallback
 * inside OrgContext, so offline/dev is unaffected.
 *
 * Exception: /invite/:token stays reachable for org-less users — accepting an
 * invite is one of the two ways OUT of onboarding.
 */
function RequireOrg({ children }) {
  const { loading, hasNoOrgs } = useOrg()
  const location = useLocation()

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-bg">
        <div
          className="h-8 w-8 rounded-full border-4 border-primary border-t-transparent animate-spin"
          role="status"
          aria-label="Loading"
        />
      </div>
    )
  }

  if (hasNoOrgs && !location.pathname.startsWith('/invite/')) {
    return <Navigate to="/onboarding" replace />
  }

  return children
}

/**
 * Workspace data providers, shared by the app shell AND the full-viewport
 * board routes (`/d/:id`). As a parent layout route they stay mounted when you
 * move between the two, so org/project/environment state is loaded once per
 * visit instead of again on every crossing.
 *
 * UiProvider stays per route: it holds page-owned UI state (topbar slot,
 * crumb label, chat ownership) that each surface sets up for itself.
 */
function WorkspaceProviders() {
  return (
    <ProtectedRoute>
      <OrgProvider>
        <ProjectProvider>
          <EnvProvider>
            <Outlet />
          </EnvProvider>
        </ProjectProvider>
      </OrgProvider>
    </ProtectedRoute>
  )
}

function AppShellWithProviders() {
  return (
    <UiProvider>
      <RequireOrg>
        <AppShell />
      </RequireOrg>
    </UiProvider>
  )
}

// ---------------------------------------------------------------------------
// App
// ---------------------------------------------------------------------------

// Fallback shown while a lazy route chunk loads. Branded + theme-aware so it
// doesn't flash a jarring colour during the brief fetch.
function RouteFallback() {
  return (
    <div
      style={{
        minHeight: '60vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
      aria-busy="true"
    >
      <BrandLoader size="lg" />
    </div>
  )
}

/**
 * Redirect the legacy /connectors/:id/data route to the unified Data page,
 * pre-selecting the connector via ?connector=<id>. Keeps old links working.
 */
function LegacyConnectorDataRedirect() {
  const { id } = useParams()
  return <Navigate to={`/data?connector=${id}`} replace />
}

/**
 * /editor/:id → /d/:id/edit
 *
 * Editing an existing board is no longer a separate page. A board lives at one
 * URL with two modes (live + edit), the way Power BI's Reading/Editing views and
 * Looker Studio's View/Edit do — so the old route redirects into edit mode.
 * /editor (no id) still exists: creating a board has no board URL to live at yet.
 */
function LegacyEditorRedirect() {
  const { id } = useParams()
  return <Navigate to={`/d/${id}/edit`} replace />
}

/**
 * The `/d/:id` route element, in live or edit mode.
 *
 * Full-viewport (no AppShell), but still needs org/project context: the page
 * calls useCanWrite() and board fetches need the X-Org-Id / X-Project-Id headers
 * the providers install — those come from the parent WorkspaceProviders route.
 * UiProvider is required too — in edit mode the embedded editor portals its
 * toolbar into the page header through UiContext's topbarSlot.
 */
function dashboardRoute({ edit = false } = {}) {
  return (
    <UiProvider>
      <DashboardViewPage edit={edit} />
    </UiProvider>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <OAuthReturn />
      {/* Single Suspense boundary for every lazy-loaded route element. Eager
          marketing routes never suspend, so the landing path is unaffected. */}
      {/* Viewport-level boundary for routes outside the app shell (AppShell has its own). */}
      <AppErrorBoundary>
      <Suspense fallback={<RouteFallback />}>
      <Routes>

        {/* ── Public routes — MainLayout (Navbar + optional Footer) ─────── */}
        <Route element={<MainLayout />}>
          <Route index element={<LandingPage />} />
          <Route path="docs" element={<DocsPage />} />
          <Route path="docs/:slug" element={<DocsPage />} />
          <Route path="compare" element={<ComparePage />} />
          <Route path="pricing" element={<PricingPage />} />
          <Route path="reporting" element={<ReportingPage />} />
          <Route path="privacy" element={<LegalPage doc="privacy" />} />
          <Route path="terms" element={<LegalPage doc="terms" />} />
        </Route>

        {/* ── Auth routes — standalone full-viewport (no Navbar/Footer) ─── */}
        <Route path="login" element={<Login />} />
        <Route path="register" element={<Register />} />
        <Route path="forgot-password" element={<ForgotPassword />} />
        <Route path="reset-password" element={<ResetPassword />} />

        {/* ── Authenticated app shell — sidebar + topbar + chat ─────────── */}
        <Route element={<WorkspaceProviders />}>
        <Route element={<AppShellWithProviders />}>
          {/* Redirect legacy /dashboard → /home */}
          <Route path="dashboard" element={<Navigate to="/home" replace />} />

          {/* Overview and Workqueue were folded into Home — keep old links working. */}
          <Route path="overview" element={<Navigate to="/home" replace />} />
          <Route path="workqueue" element={<Navigate to="/home" replace />} />
          {/* Top-level workspace nav items */}
          <Route path="home" element={<HomePage />} />
          <Route path="invite/:token" element={<InviteAcceptPage />} />
          <Route path="connectors" element={<ConnectorsPage />} />
          {/* Legacy connector data route → unified Data page (deep-linked). */}
          <Route path="connectors/:id/data" element={<LegacyConnectorDataRedirect />} />
          <Route path="data" element={<DataExplorerPage />} />
          <Route path="queries" element={<QueriesPage />} />
          <Route path="queries/:id" element={<QueriesPage />} />
          <Route path="queries/blend" element={<BlendBuilder />} />
          <Route path="dashboards" element={<DashboardsPage />} />
          <Route path="flows" element={<FlowsPage />} />
          <Route path="flows/:id" element={<FlowsPage />} />
          {/* Metrics are now authored on the query (config.metric); the
              standalone Metrics page is gone. Redirect old links to Queries. */}
          <Route path="metrics" element={<Navigate to="/queries" replace />} />
          <Route path="metrics/:id" element={<Navigate to="/queries" replace />} />
          <Route path="watches" element={<WatchesPage />} />
          {/* Automations folded into Flows — the /flows overview now owns
              schedules & runs. Keep old links working. */}
          <Route path="automations" element={<Navigate to="/flows" replace />} />
          {/* Usage moved into Settings — keep the old route as a redirect. */}
          <Route path="usage" element={<Navigate to="/settings/usage" replace />} />
          <Route path="editor" element={<EditorPage />} />
          <Route path="editor/:id" element={<LegacyEditorRedirect />} />
          {/* Playground merged into Queries — keep route as a redirect so old links work */}
          <Route path="playground" element={<Navigate to="/queries" replace />} />
          {/* Settings — sub-nav layout with per-section routes */}
          <Route path="settings" element={<SettingsLayout />}>
            {/* /settings → /settings/profile */}
            <Route index element={<Navigate to="profile" replace />} />
            <Route path="profile" element={<ProfileSettings />} />
            <Route path="organization" element={<OrgSettings />} />
            <Route path="members" element={<MembersSettings />} />
            <Route path="integrations" element={<IntegrationsSettings />} />
            <Route path="ai-providers" element={<AiProvidersSettings />} />
            <Route path="bridges" element={<BridgesSettings />} />
            <Route path="usage" element={<UsageSettings />} />
            <Route path="project" element={<ProjectSettings />} />
            <Route path="security" element={<SecuritySettings />} />
            <Route path="mcp" element={<McpSettings />} />
            <Route path="connections" element={<ConnectionsSettings />} />
            <Route path="access-grants" element={<AccessGrantsSettings />} />
          </Route>
          {/* Admin portal — superadmin only (non-admins see a 404-style view) */}
          <Route path="admin" element={<AdminLayout />}>
            <Route index element={<AdminOverviewPage />} />
            <Route path="users" element={<AdminUsersPage />} />
            <Route path="orgs" element={<AdminOrgsPage />} />
            <Route path="orgs/:id" element={<AdminOrgDetailPage />} />
            <Route path="audit" element={<AdminAuditPage />} />
          </Route>

          {/* EE-only: /billing — rendered only when EE module is loaded and
              billing feature is enabled.  Core never statically imports src/ee;
              EeBillingSlot reads the component from the slot registry at runtime.
              BillingFrontendAgent (Phase 2) fills the 'billing-page' slot. */}
          <Route
            path="billing"
            element={
              <Suspense fallback={null}>
                <EeBillingSlot />
              </Suspense>
            }
          />
        </Route>

        {/* A board lives at ONE url with two modes. `/d/:id` is the live view;
            `/d/:id/edit` is the same page in edit mode (canWrite only — the page
            itself redirects viewers back to live). Kept as a path segment rather
            than ?mode=edit because this route's query string is already the
            user's namespace (variables, _tab, _token, _embed).

            Full-viewport (no AppShell), inside the shared WorkspaceProviders so
            opening a board from the shell does not reload org/project state.
            Both modes share `dashboardRoute()` — they are the same page. */}
        <Route path="d/:id" element={dashboardRoute()} />
        <Route path="d/:id/edit" element={dashboardRoute({ edit: true })} />
        </Route>

        {/* ── Full-viewport authenticated routes (no AppShell) ─────────── */}
        {/* An AI app (claude.ai, ChatGPT) sends the user here to approve a
            connection. Outside the shell: it's a sign-in-style screen, and it
            must not depend on an active org — the user picks one on it. */}
        <Route
          path="oauth/consent"
          element={
            <ProtectedRoute>
              <OAuthConsentPage />
            </ProtectedRoute>
          }
        />
        {/* Forced onboarding for users with zero org memberships (e.g. new
            Google OAuth users). Outside the shell + OrgProvider on purpose:
            it fetches /orgs itself and bounces to /home when orgs exist. */}
        <Route
          path="onboarding"
          element={
            <ProtectedRoute>
              <OnboardingPage />
            </ProtectedRoute>
          }
        />
        {/* ── Dev only ─────────────────────────────────────────────────── */}
        {IllustrationGallery && <Route path="dev/illustrations" element={<IllustrationGallery />} />}
        {EmailPreview && (
          <Route path="dev/emails" element={<ProtectedRoute><EmailPreview /></ProtectedRoute>} />
        )}

        {/* ── Catch-all ────────────────────────────────────────────────── */}
        <Route path="*" element={<NotFound />} />

      </Routes>
      </Suspense>
      </AppErrorBoundary>
    </AuthProvider>
  )
}
