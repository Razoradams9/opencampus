# System architecture

Status: **proposed** evolution of the existing system.

## 1. Today

```mermaid
flowchart LR
    B[Browser: React 19 SPA<br/>Vite, Tailwind, history router] -->|/api via Vite proxy or same origin| API[FastAPI app<br/>sync SQLAlchemy 2.0]
    API --> PG[(PostgreSQL 16<br/>RLS, opencampus_app)]
    API -->|optional| LLM[Anthropic API]
    API -->|smtp or dev_file| MAIL[Email]
    API --- T[In-process threads:<br/>notification dispatch + sweeper]
    CLI[python -m app.cli] --> PG
    ALE[Alembic as opencampus_owner] --> PG
```

One deployable backend, one database, one SPA. This stays.

## Why a modular monolith

**Decision: retain the modular monolith.**

| Factor | Assessment |
|---|---|
| Team and deployment | One university, one deployment, small team. Microservices multiply deployments, on-call surface and failure modes without a matching benefit |
| Data consistency | Core ERP operations are cross-domain *and* need atomicity: publishing results updates results, academic standing, audit and notifications; recording a payment updates invoices, ledgers and audit. One PostgreSQL transaction gives this for free; services would need sagas/outbox choreography for every flow |
| Security model | Tenant RLS, composite FKs and transaction-local context are database-level guarantees that only work if domains share the database |
| Scale | ~10⁴–10⁵ students and a few thousand staff are well within one PostgreSQL instance and a horizontally scaled stateless API tier |
| Load shape | Peaks (registration, result day, fee deadlines) are handled by API replicas, caching of published results, and background jobs — not by splitting services |

**What would justify extraction later** (none present today): a component
with a different scaling profile (e.g. a public results portal under
extreme load could be served from a static/cached read model), a
third-party product replacing a module (accounting, library), or a hard
isolation requirement (payroll in a separate database). The module
boundaries below keep these options open.

No message broker: the transactional outbox and a Postgres `jobs` table
(`SKIP LOCKED`) cover asynchronous work at this scale.

## 3. Module structure

Current code is layered (`app/models`, `app/services`, `app/api`). New
domains are added as **modules** that keep the same internal layering:

```
backend/app/
  core/            config, security, errors           (existing)
  db/              session, base, RLS context          (existing)
  platform/        audit, workflow, documents, jobs, reporting, authz   (new)
  notifications/   outbox, dispatch, sweeper           (existing → platform later)
  modules/
    organisation/  models.py  schemas.py  service.py  api.py  policies.py
    access/        roles, permissions, assignments
    academic/      programmes, terms, catalogue, regulations, curricula
    admissions/
    sis/
    teaching/      sections, attendance
    exams/
    finance/
    hr/
    ...
  models/, services/, api/   existing CP code — unchanged; moved into
                             modules only when touched for other reasons
```

Rules:

1. A module's **tables are written only by that module's services**.
2. Other modules call its **public service functions** (listed in the
   module's `__init__.py`) and receive Pydantic schemas or plain values,
   not ORM objects to mutate.
3. Cross-module reads that need joins for performance use **read
   services/views** owned by the data's module.
4. `platform/` never imports from `modules/`; modules register handlers
   (workflow effects, notification builders, document policies) with it.
5. An import-rule test (e.g. `import-linter` or a small AST test in the
   suite) fails the build on forbidden imports.
6. All modules share one SQLAlchemy `Base`, one Alembic history, one
   session per request, one transaction per request (existing pattern).

## 4. Request pipeline (unchanged foundations)

1. `get_principal` — validate access token and server session (existing).
2. `get_tenant` — active membership, transaction-local tenant/user context
   (existing).
3. `authz.require(...)` / `authz.scope(...)` — permission + organisational
   scope → `Grant` (new, [permission-architecture.md](permission-architecture.md)).
4. Service — business rules, separation of duties, audit, outbox.
5. Commit — outbox dispatch after commit (existing `after_commit` hook).

## 5. API contracts

- REST + JSON under `/api/<module>/...`, documented by FastAPI's OpenAPI
  schema, which is **the contract** shared by every client.
- Existing paths (`/api/academic/courses`, …) are kept; new university
  concepts get new paths (`/api/academic/programmes`) rather than
  repurposing old ones. Breaking changes require a new path and a
  deprecation period, not silent changes.
- Conventions already in use and kept: strict request models (unknown fields
  → 422), stable error `code`s, UTC timestamps with `Z`, pagination via
  `limit`/`offset`, 404 for out-of-scope ids, rate limits on expensive or
  abusable endpoints.
- `GET /api/auth/me` grows a capability summary (permissions with scope
  labels) for client navigation only.
- A generated TypeScript client from OpenAPI is recommended once the API
  surface grows (open decision) to stop hand-maintained types drifting.

## 6. Clients

Initial target: **one React application with experience-specific route
groups**, not separate apps.

| Experience | Route group | Audience | Navigation source |
|---|---|---|---|
| Student | `/` (existing pages: dashboard, timetable, learning, assignments, calendar, …) | students | membership type + capabilities |
| Faculty / teaching | `/teach/*` (sections, attendance, marks entry, coursework) | faculty | relationship facts + capabilities |
| Administration | `/admin/*` (existing) split by domain: `/admin/org`, `/admin/academic`, `/admin/exams`, `/admin/finance`, `/admin/hr` | staff with scoped roles | capabilities with scope switcher (unit picker) |
| Executive reporting | `/insights/*` | leadership, deans, HoDs | `reports.*` capabilities |
| Applicant portal | `/apply/*` | applicants (pre-membership identities) | separate, minimal; decision on applicant identity pending |

Evolution steps:

1. Replace role-based sidebar logic (`Sidebar.tsx`) with capability-based
   navigation from `/api/auth/me`.
2. Introduce lazy-loaded route bundles per experience (Vite code splitting)
   — today the SPA ships as one ~500 kB JavaScript bundle and the build already warns.
3. Add a **scope switcher** for staff with assignments in several units.
4. Extract shared UI (`components/ui`) and API clients (`lib/*`) into
   internal packages *only if* separate apps are later justified (e.g. a
   mobile app). Even then, they consume the same API; no business logic is
   duplicated in clients.

The existing History-API router (`src/lib/router.tsx`) is sufficient for
route groups; a routing library is an open decision only if nested layouts
and data loading become unwieldy.

## 7. Integration boundaries

Every external system is behind a protocol in the backend; none is chosen
or implemented by this architecture.

| Integration | Boundary | Status |
|---|---|---|
| LLM provider | `ai/providers/base.py` `LLMProvider` | **existing** (Anthropic or none) |
| Email | `services/email.py` (dev_file, smtp) | **existing** |
| Calendar sync | `calendar/sync.py` `CalendarSyncProvider` | interface only, no provider (existing) |
| File storage | `services/storage.py` `FileStorage` | interface only, no provider (existing) |
| SMS / push | `DeliveryChannel` | proposed |
| Payment gateway | `PaymentGateway` (create order, verify callback signature, refund) | proposed |
| Accounting system export | `LedgerExporter` (if GL is not built in) | proposed |
| Academic Bank of Credits / DigiLocker | `CreditRegistryAdapter`, `CertificatePublisher` | proposed; requires official registration |
| SSO (SAML/OIDC) | auth provider in `services/auth.py` | proposed |
| Biometric attendance devices | inbound import API | proposed |
| Library system | `LibraryAdapter` or native module | build-vs-integrate decision |

Inbound integrations (webhooks, device imports) authenticate with
per-integration credentials stored hashed, are rate limited, idempotent and
audited.

## 8. Deployment shape (M12)

```mermaid
flowchart LR
    U[Users] --> LB[Reverse proxy / TLS]
    LB --> W1[API replica]
    LB --> W2[API replica]
    LB --> STATIC[SPA static files / CDN]
    W1 & W2 --> PG[(PostgreSQL primary)]
    PG --> REP[(Read replica - only if measured need)]
    WK[Worker process: jobs, outbox sweeper] --> PG
    W1 & W2 & WK --> OBJ[(Object storage)]
```

Stateless API replicas (sessions are in the database already), one worker
process for jobs, backups with point-in-time recovery, secrets from the
environment. Details belong to M12.
