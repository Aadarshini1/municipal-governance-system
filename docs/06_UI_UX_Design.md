# Module 6: UI/UX Design
## Smart Municipal Governance & Civic Complaint Management System

---

## 1. Design Brief (self-defined, per subject)

**Subject**: a civic complaint pipeline — a citizen's report physically travels through a chain of accountable people (councillor → worker → back to citizen). **Audience**: two very different groups on the same system — citizens (broad public, mixed digital literacy, mostly mobile) and officials (councillor/worker/commissioner/admin, mostly desktop, need dense data fast). **Each page's single job**: never mix these — citizen-facing pages optimize for *reassurance and clarity of one complaint's status*; official-facing pages optimize for *fast triage across many complaints at once*.

This is a **government-grade trust product**, not a consumer app — it should read as competent, official, and calm, not playful, and not a generic SaaS dashboard template either. The chosen visual metaphor: a complaint's lifecycle is a **transit line** — it moves through fixed stations (Reported → Ward-Routed → Assigned → In Progress → Verified → Resolved) the way a train moves through a metro line. This is genuinely structural (the workflow *is* a fixed sequence — Module 1's lifecycle diagram), not decoration, so it's used as the signature element rather than generic numbered steps.

---

## 2. Design Token System

### Color (6 named values)
| Token | Hex | Use |
|---|---|---|
| `ink-navy` | `#16233F` | Primary text, headers, official nav chrome — conveys institutional weight |
| `paper` | `#F6F5F2` | Base background — warm-neutral, not stark white (approachable, not clinical) |
| `civic-gold` | `#B8863E` | Primary accent — CTAs, active line-state, focus rings. Deliberately a municipal-seal gold, not the common AI-default terracotta (#D97757) or acid accents |
| `route-teal` | `#2A6F77` | The "transit line" itself + in-progress states — distinct hue from the gold accent so the line reads clearly against buttons |
| `signal-green` | `#2F7D4F` | Resolved / success states |
| `signal-red` | `#B23A34` | Escalated / overdue / error states |

Neutral hairlines/dividers: `#DBD8D1` (warm gray, not cool gray, to match `paper`).

### Type (3 roles)
- **Display**: *Zilla Slab* (semi-bold/bold) — a civic slab serif, evokes municipal signage/plaques without being a stuffy government-document serif. Used only for page titles and station names on the transit line — restraint matters, this is not body text.
- **Body**: *IBM Plex Sans* — humanist, highly legible at small sizes, works equally well dense (official dashboards) or spacious (citizen forms).
- **Utility/data**: *IBM Plex Mono* — complaint IDs, timestamps, coordinates, ward codes. Monospace signals "this is a precise record," which matters for an accountability product.

Type scale: 12 / 14 / 16 / 20 / 28 / 40 (px), restrained — officials' dashboards need density, so no oversized hero type outside the citizen-facing landing page.

### Layout concept
- **Citizen surfaces**: single-column, generous spacing, map-first where relevant, one primary action per screen.
- **Official surfaces**: dense multi-column data tables/cards, filter rails, map as a secondary panel not the hero.
- **Shared signature**: the horizontal (desktop) / vertical (mobile) **status line** — see wireframe below — appears on every complaint detail view, citizen or official, as the one consistent visual thread tying both audiences to the same underlying workflow.

### Signature element: the Status Line
```
Reported ●───────● Ward-Routed ───────○ Assigned ───────○ In Progress ───────○ Verified ───────○ Resolved
         (filled = complete, hollow = pending, teal fill = current active station)
```
Renders identically (same component) on the citizen tracking page and the councillor/worker detail view — reinforcing that both sides are looking at the same real pipeline, not different systems.

---

## 3. Page Inventory & Navigation Flow by Role

### 3.1 Citizen
```mermaid
flowchart LR
    Land[Landing] --> Auth[Register / Login]
    Auth --> Dash[Citizen Dashboard]
    Dash --> New[Report Complaint]
    New --> Photo[Add Photo/Video + GPS]
    Photo --> Confirm[Confirm AI-Suggested Category]
    Confirm --> Submitted[Complaint Submitted]
    Submitted --> Track[Track Complaint — Status Line]
    Dash --> History[Complaint History]
    History --> Track
    Track --> OTP[Share OTP to Worker]
    Track --> Rate[Rate Resolved Complaint]
    Dash --> Notifs[Notifications]
```
Pages: Landing, Register/Login, Citizen Dashboard, Report Complaint (multi-step: photo → GPS → description → category confirm), Complaint Detail/Tracking, Complaint History, Notifications, Rate & Review.

### 3.2 Ward Councillor
```mermaid
flowchart LR
    Login[Login] --> WDash[Ward Dashboard]
    WDash --> Queue[Complaint Queue — filterable]
    Queue --> Detail[Complaint Detail]
    Detail --> Assign[Assign Worker]
    Detail --> Approve[Review & Approve Closure]
    WDash --> Analytics[Ward Analytics]
    WDash --> WardMap[Ward Map / Heatmap]
```
Pages: Ward Dashboard (SLA-risk sorted queue), Complaint Detail (with assign/approve actions + status line), Ward Analytics, Ward Map.

### 3.3 Field Worker (mobile-first)
```mermaid
flowchart LR
    Login[Login] --> Jobs[Assigned Jobs List]
    Jobs --> JobDetail[Job Detail + Navigate]
    JobDetail --> OTPEntry[Enter Citizen OTP]
    OTPEntry --> Before[Upload Before Photo]
    Before --> InProg[Mark In Progress]
    InProg --> After[Upload After Photo]
    After --> Complete[Mark Complete]
    Jobs --> Perf[My Performance]
```
Pages: Assigned Jobs (list + map), Job Detail (single-focus, large tap targets), My Performance. Deliberately the smallest page count — worker UI optimizes for one-handed, on-site, possibly poor-connectivity use.

### 3.4 Commissioner
```mermaid
flowchart LR
    Login[Login] --> CityDash[City-Wide Dashboard]
    CityDash --> Heatmap[Heatmaps]
    CityDash --> Escalations[Escalated Complaints]
    CityDash --> Rankings[Councillor Rankings]
    CityDash --> WorkerPerf[Worker Performance]
    CityDash --> Reports[Monthly Reports]
```
Pages: City-Wide Dashboard, Heatmaps, Escalation Queue, Councillor Rankings, Worker Performance, Reports (generate/download).

### 3.5 Admin
```mermaid
flowchart LR
    Login[Login] --> AdminHome[Admin Home]
    AdminHome --> Users[Manage Users]
    AdminHome --> Wards[Manage Wards + Boundary Upload]
    AdminHome --> Categories[Manage Categories + SLA Config]
    AdminHome --> Roles[Manage Roles/Permissions]
    AdminHome --> Audit[Audit Logs]
    AdminHome --> Settings[System Settings]
```
Pages: Admin Home, Manage Users, Manage Wards (incl. boundary GeoJSON/KML upload from Module 5), Manage Categories & SLA, Manage Roles/Permissions, Audit Logs, System Settings.

---

## 4. Key Wireframes (ASCII)

### 4.1 Citizen — Report Complaint (mobile)
```
┌─────────────────────────────┐
│ ← Report an Issue            │
├─────────────────────────────┤
│  [   Camera / Upload Area  ] │
│  [   tap to add photo      ] │
├─────────────────────────────┤
│  📍 Location: auto-detected  │
│     123 MG Road (adjust pin) │
├─────────────────────────────┤
│  Describe the issue           │
│  ┌───────────────────────┐   │
│  │                       │   │
│  └───────────────────────┘   │
├─────────────────────────────┤
│  Suggested category:          │
│  🕳  Pothole   (AI, 92%)      │
│  [ change category ]          │
├─────────────────────────────┤
│  [      Submit Complaint    ] │
└─────────────────────────────┘
```

### 4.2 Councillor — Complaint Detail (desktop)
```
┌──────────────────────────────────────────────────────────────────┐
│ Complaint #NC-2026-04821                         Ward 12 · HIGH    │
├──────────────────────────────────────────────────────────────────┤
│ Reported ●──● Routed ●──○ Assigned ○──○ In Progress ○──○ Resolved  │
├───────────────────────────────┬──────────────────────────────────┤
│ [ photo ]  Pothole on MG Road   │  Citizen: R. Iyer                │
│ Filed: 2 days ago · SLA: 22h left│  Category: Pothole / Road Damage │
│                                  │  Priority: HIGH (AI + size)      │
│  [ small map with pin ]          │                                  │
├───────────────────────────────┴──────────────────────────────────┤
│  [ Assign Worker ▾ ]     [ View Duplicate Candidates (2) ]         │
└──────────────────────────────────────────────────────────────────┘
```

---

## 5. Accessibility & Responsive Baseline (non-negotiable, per every page)

- Color contrast meets WCAG AA at minimum for all text/background pairs above (verified against `paper` and `ink-navy`).
- All interactive elements have a visible keyboard focus ring (`civic-gold` outline).
- Status conveyed by color is always paired with text/icon (colorblind-safe) — e.g. the status line never relies on green/red alone.
- Citizen-facing flows work down to a 360px-wide viewport; official dashboards degrade to a stacked single-column layout below 768px rather than horizontally scrolling tables.
- `prefers-reduced-motion` respected — the status-line "fill" animation becomes an instant state change, not a transition.

---

## 6. Next Module

**Module 7: Backend Setup** — FastAPI project scaffold, Clean Architecture folder structure, repository/service/DI wiring, and the base module template every domain module (from Module 2's boundaries) will follow.

Say **"approved, proceed to Module 7"**, or flag design changes first.
