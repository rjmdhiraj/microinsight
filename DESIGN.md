# MicroInsight: Design Specification

## 1. Design intent
A calm, precise, premium interface for engineers. Inspired by the design philosophy of
macOS, Linear, Vercel and Datadog. Capture the philosophy, never copy proprietary assets.

Feel: minimal, intelligent, trustworthy, information-dense without clutter.
Usability and density come before decoration. Desktop is the primary experience.

## 2. Design tokens (single source of truth, implement as CSS variables + Tailwind theme)

### Color: Light
- bg: #FFFFFF
- bg-subtle: #FAFAF8 (warm off-white)
- surface: #F5F5F7
- surface-raised: #FFFFFF
- border: rgba(0,0,0,0.08)
- text: #1D1D1F
- text-secondary: #6E6E73
- text-tertiary: #8E8E93
- accent: #0071E3

### Color: Dark
- bg: #0B0B0D
- bg-subtle: #111113
- surface: #1C1C1E
- surface-raised: #2C2C2E
- border: rgba(255,255,255,0.10)
- text: #F5F5F7
- text-secondary: #A1A1A6
- text-tertiary: #6E6E73
- accent: #2997FF

### Status colors (meaning must stay consistent, never use them decoratively)
- healthy: green (#30B350 light / #30D158 dark)
- degraded: amber (#E08A00 light / #FF9F0A dark)
- critical: red (#E5383B light / #FF453A dark)
- unknown: gray (#8E8E93)
- maintenance: blue-gray (#5E7CE2)
Never rely on color alone. Pair with icon or label.

### Evidence-type colors (RCA view)
- Observed fact: solid neutral marker
- Correlated evidence: accent outline marker
- AI hypothesis: dashed outline + "Inference" label
- Suggested remediation: subtle green-tinted marker

### Radii
sm 8px, md 12px, lg 16px, xl 24px (overlays and dialogs)

### Spacing
4px base scale: 4, 8, 12, 16, 24, 32, 48, 64

### Elevation
Soft, low-opacity shadows. Content cards use border + subtle shadow, not heavy blur.

### Typography
- Font: Geist (primary) or Inter. Do NOT use SF Pro on the web (licensing).
- Mono: Geist Mono or JetBrains Mono for logs, IDs, code.
- Scale: 12 / 13 / 14 (body) / 16 / 20 / 28 / 40 (hero)
- Tabular numerals (`font-variant-numeric: tabular-nums`) on all metrics and tables.
- Line height 1.4-1.6 for text, tighter for large headings.
- Large metrics use light-to-medium weight, small uppercase labels use medium weight.

## 3. Glass usage (selective)
Use translucent backdrop-blur ONLY for: floating nav/toolbars, command palette, popovers,
menus, toasts, modals.
Properties: backdrop-filter blur(20-30px), saturation boost, semi-transparent fill,
1px inner border, faint top highlight.
Content surfaces (cards, tables, charts, log lists) stay opaque and readable.
Provide a solid fallback where `backdrop-filter` is unsupported.

## 4. App shell
**Sidebar** (collapsible, native feel, smooth transition, active highlight, workspace switcher, user menu):
- WORKSPACE: Overview, Services
- OBSERVABILITY: Metrics, Logs, Traces, Service Topology
- INTELLIGENCE: Anomalies, Root Cause Analysis
- OPERATIONS: Incidents, Alerts
- MANAGEMENT: Team, Settings
(Add Applications, Websites, Reports, Integrations, Billing later when those features exist.
No dead links: do not show nav items for unbuilt pages.)

**Top bar:** breadcrumbs, global search, Cmd/Ctrl+K command palette, time range selector,
environment selector, notification center, user avatar.

**Command palette:** navigation plus common actions (go to page, open incident, search services,
switch workspace, toggle theme). Full keyboard support.

## 5. Pages (build in this order, one at a time)
1. **Onboarding**: Welcome, create workspace, register app, choose integration, install OTel
   (copyable snippets), connect collector, verify ingestion live, see first dashboard.
   Helpful error messages and live connection status.
2. **Overview**: hero health statement computed from real health state
   (never hardcoded), then metrics: availability, active services, requests/sec, error rate,
   avg latency, active incidents. Charts: traffic, latency, error rate. Service health summary,
   recent incidents, insights, recent activity.
3. **Service Topology**: nodes with health, directed edges with volume/latency/error rate,
   hover info, click-to-inspect, zoom/pan, filter unhealthy, highlight affected dependencies,
   restrained incident-propagation animation. Must stay readable at dozens of services.
4. **Incident / RCA**: "Incident detected" header, probable root cause statement, timeline,
   affected services, related anomalies, supporting logs, relevant traces, dependency graph,
   explanation, recommended actions. Progressive disclosure. Visually distinguish observed facts,
   correlated evidence, AI hypotheses, and remediation. Confidence score comes only from the
   engine output, with a link/popover to how it was calculated. Show "Further investigation
   required" when applicable.
5. **Logs explorer**: search, filters, severity badges, timestamp, service, trace ID,
   expandable structured JSON viewer, jump to trace.
6. **Traces**: timeline waterfall, span hierarchy, service boundaries, latency breakdown,
   failed spans highlighted, jump to related logs.
7. **Metrics explorer**: metric picker, time range, filters, comparison period, historical trend.
8. **Anomalies / Alerts / Incidents lists, Team, Settings.**
Later: landing, pricing, billing, admin.

## 6. Data honesty rules
- Every chart, status and number comes from the real API.
- Until the backend exists, use a typed mock API layer and show a visible "Sample data" badge.
- Every page has loading (skeleton), empty, and error states.
- No fake live updates.

## 7. Motion
- Framer Motion, spring-based, natural easing, no exaggerated bounce.
- Page transitions, progressive reveals, gentle hover elevation, button press compression,
  smooth chart updates, refined modal transitions.
- Avoid parallax, infinite decorative loops, particles, floating objects.
- Respect `prefers-reduced-motion` everywhere.
- Every animation must have a purpose.

## 8. Responsive
- Desktop/laptop: full experience.
- Tablet: collapsible sidebar, simplified panels.
- Mobile: redesign hierarchy rather than shrinking. Prioritize service health, active incidents,
  critical alerts, and incident inspection. Simplified navigation (bottom bar or sheet).

## 9. Technical standards
- Next.js (verify latest stable compatible version), React 19, strict TypeScript.
- Tailwind with tokens defined centrally. shadcn/ui, Lucide, Recharts, TanStack Query, Framer Motion.
- Server Components where appropriate.
- Separate presentational components from data/business logic.
- Semantic HTML, full keyboard navigation, visible focus states, WCAG 2.2 AA contrast.
- Light and dark mode on every screen.
- SEO and optimized images on public pages.

## 10. Per-screen quality checklist (run before calling a screen done)
1. Premium and calm, not a generic SaaS template?
2. Is the hierarchy immediately clear?
3. Any unnecessary clutter?
4. Spacing and alignment consistent with tokens?
5. Animations natural and reduced-motion safe?
6. Glass used only on overlays?
7. Accessible (keyboard, contrast, labels)?
8. Works in light and dark?
9. Easy for engineers to scan under stress?
10. Does every button and link actually work, with real data?

## 11. Build order for the UI
1. Tokens + Tailwind theme + dark mode
2. App shell (sidebar, top bar, command palette)
3. Shared components (stat card, status badge, chart wrapper, skeletons, empty/error states)
4. Pages in the order of section 5, one per task, stopping for review each time
