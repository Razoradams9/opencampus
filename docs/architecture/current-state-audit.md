# Current-state audit

Audited against `main` at commit `f43c162` (2026-11-29): 39 commits, 16
Alembic revisions (`0001`–`0016`), 21 backend test modules (344 test
functions, 437 test cases including parametrised ones, all passing at the
last full run). Historical milestone labels are written **CP-M*n*** — see
[the numbering note](university-erp-vision.md#milestone-numbering-important).

Classification key:

- **R** — implemented and reusable as is
- **P** — partially implemented
- **N** — planned but not implemented
- **M** — implemented, but needs architectural modification for a university
- **?** — unknown or requires verification

## 1. Repository shape

| Path | Contents (actual) |
|---|---|
| `backend/app/models/` | 17 model modules, one per CP feature (identity, course, enrolment, timetable, resource, coursework, announcement, membership_admin, ai, community, notification, calendar, rate_limit, password_reset, …) |
| `backend/app/services/` | layered services: `auth`, `institutions`, `password_reset`, `rate_limit`, `email`, `storage`, `community`, `academic/*`, `admin/*` |
| `backend/app/api/` | FastAPI routers; `deps.py` holds `get_principal`, `get_tenant`, `require_roles`, `require_platform_admin` |
| `backend/app/ai/` | provider abstraction (`providers/base.py`, `anthropic_provider.py`), assistant orchestration, retrieval, prompts, learning analytics |
| `backend/app/notifications/` | transactional outbox, dispatcher, sweeper |
| `backend/app/calendar/` | calendar derivation, ICS writer, feed tokens, empty sync-provider protocol |
| `backend/app/cli.py` | operator commands (platform admin, demo seeds, sweeps) |
| `backend/db/init/01-roles.sh` | creates `opencampus_owner` (migrations) and `opencampus_app` (runtime, `NOBYPASSRLS`) |
| `frontend/src/pages/` | 17 pages + `admin/` (9 files) |
| `frontend/src/lib/` | API clients per area, `router.tsx` (history-API router), `useApi` |
| `frontend/src/data/demo.ts` | **demo data still used by the home dashboard** |
| `docs/` | `academic.md`, `administration.md`, `ai.md`, `community.md`, `design-system.md`, `security.md` |
| `scripts/start.ps1`, `stop.ps1` | Windows one-click start; writes `OPENCAMPUS_DB_PORT=15432` into `backend/.env` on first run (Compose default is 5432 when unset) |

Layout is **layered** (models / schemas / services / api), not
domain-packaged. Services take a `TenantContext` and enforce role rules.

## 2. Inventory

| Area | Existing implementation | Missing capability | Required architectural change | Class |
|---|---|---|---|---|
| **Users & authentication** | `users` (global), Argon2id hashes, HS256 JWT access token held in memory, opaque rotating refresh token in HttpOnly cookie, server-side `auth_sessions` with revocation, CSRF double-submit, password reset with hashed single-use tokens | MFA, email verification, SSO/SAML/OIDC, key rotation (`kid`), account lockout policy beyond rate limits | None structural. Add MFA and step-up auth before finance/exam/HR staff go live | **R** |
| **Rate limiting** | Postgres-backed fixed-window limiter (`rate_limit_buckets`), per-policy config, used by auth, AI, community, calendar | Sliding windows, per-tenant quotas | None | **R** |
| **Tenant model** | `institutions` = tenant; session carries `active_institution_id`; `get_tenant` verifies active membership; every tenant table has `institution_id NOT NULL` | — | Keep: the **university is the tenant**. Organisational units live *inside* it | **R** |
| **RLS & DB roles** | RLS enabled + forced on every tenant table; transaction-local `app.tenant_id`/`app.user_id`; composite `(institution_id, id)` FKs; no DELETE grants on history; append-only grades/submissions; owner-only notifications and feeds | Domain-level barriers (finance vs exams vs HR) | Add optional capability-gated policies for sensitive domains ([permission-architecture.md](permission-architecture.md#how-scope-interacts-with-rls)) | **R** |
| **Roles** | `MembershipRole` enum: `student`, `faculty`, `college_admin` (one role per membership); `users.is_platform_admin` (CLI-only) | Non-teaching staff, HoD, dean, registrar, exam/finance/HR staff, leadership; scoped and dated assignments; delegation | **Major.** Add scoped role assignments; `college_admin` becomes a transitional, then reduced, role. the 56 references to `is_admin()` or `college_admin` across 25 backend files must route through explicit permission checks | **M** |
| **Organisation** | None. Courses hang directly off the institution | Faculties/schools, departments, administrative units, unit heads, effective dating | New `org_units` (+ closure) and ownership columns on academic tables | **N** |
| **Institution profile** | Name, timezone, contact, `current_academic_year`/`current_academic_period` as free text | Structured calendar | Superseded by `academic_terms` | **M** |
| **Programmes ("courses")** | `courses`: code, name, `degree_level` (certificate…doctorate), `duration_semesters`, status | Owning department, regulations, curriculum versions, exit qualifications | `courses` *is* the programme. Keep the table, add `owning_unit_id`; expose as "programme" in new APIs/UI. Do not rename the table | **M** |
| **Subjects** | `subjects`: per-course, `semester`, `credits` (numeric), status | Department-owned catalogue shared across programmes, electives/categories, prerequisites, L-T-P, assessment scheme, outcomes | Introduce `catalogue_courses` + `curriculum_items`; map each existing subject to both. Keep `subjects` as the CP compatibility layer until consumers migrate | **M** |
| **Academic periods** | `academic_year` (`YYYY-YY`) and `academic_period` (free text) strings on enrolments and faculty assignments | Term entities with dates, types, registration windows | New `academic_years` / `academic_terms`; backfill from distinct strings; add `term_id` FKs | **M** |
| **Enrolments** | `enrolments`: student × course × year × period, status active/suspended/withdrawn/completed, history kept | Programme admission (cohort, regulation, roll number), term registration, course/section registration, progression | Split into `programme_enrolments` (admission-level) and `term_registrations`/`course_registrations`. Existing rows become programme enrolments + term registrations | **M** |
| **Faculty assignments** | `faculty_assignments`: subject × faculty × year × period, active/ended | Class sections, multiple instructors, workload | `class_sections` + `section_instructors`; existing rows map to a default section | **M** |
| **Timetable** | `rooms`, `class_sessions` with room/faculty overlap detection, timezone-correct weeks, cancellation | Section-level sessions, recurring patterns, room booking for non-class events | Re-point sessions at sections; keep overlap logic | **P** |
| **Attendance** | None | Attendance capture, condonation, eligibility | New, depends on sections and sessions | **N** |
| **Learning resources** | Notes and links per subject, draft/published/archived; **no file storage provider** (`get_file_storage()` returns `None`) | Files, versions, access policies | Use the shared document service once a storage provider exists | **P** |
| **Assignments & submissions** | Assignments, append-only submissions and grades, late policies | Rubrics, CO mapping, link to internal assessment components | Coursework becomes one source of *internal assessment* marks | **P** |
| **Announcements** | Audiences: institution / course / subject / subject_students | Faculty-, department-, programme-, staff-only audiences | Add `org_unit` audience kinds | **M** |
| **Administration (CP-M5)** | Dashboard stats, institution settings, member list/role/suspend, invitations (hashed tokens), `membership_events` history, academic admin pages | Org admin, role assignment admin, approvals | Admin UI splits into unit-scoped admin areas | **P** |
| **Audit** | `membership_events` (append-only, role/status changes); outbox events; no general audit log (`docs/security.md` lists it as a gap) | Uniform audit of administrative and academic changes | New `audit_events` (shared service) | **P** |
| **Notifications (CP-M7.2)** | Transactional outbox, idempotent per-recipient delivery, preferences, sweeper with retries, in-app only | Email/SMS/push delivery tracking, staff-domain events | Add `notification_deliveries` per channel; keep outbox | **R** |
| **Community (CP-M7.1)** | Institution/course/subject communities, threads, replies, moderation, soft removal | Department/faculty communities | Add org-unit kind later; low priority | **R** |
| **Calendar (CP-M7.3)** | Derived calendar (sessions, deadlines, notices), ICS export, hashed feed tokens, empty sync adapter | Academic calendar events (holidays, exam periods) | Add `academic_calendar_events` per term; derive as today | **R** |
| **AI (CP-M6)** | Provider abstraction (Anthropic or `none`), assistant with stored conversations, permission-aware retrieval over resources/assignments (Postgres FTS), learning analytics; rate limited; refuses to fabricate when unavailable | Institutional analytics, governance of what data may be sent to a provider | Extend retrieval only through domain read services that apply scope; add a data-class allowlist for AI context | **R/M** |
| **Email** | `dev_file` (dev only) and `smtp` modes | Templates per domain, delivery tracking | Notification delivery channel | **P** |
| **Background work** | In-process thread pool + periodic sweeper thread; CLI equivalents | Durable jobs for imports, exports, result processing | Postgres job table (`SKIP LOCKED`), generalising the outbox | **P** |
| **Reporting** | Admin overview counts only | Unit/faculty/university reports, exports | Permission-aware read services + export jobs | **N** |
| **Documents & workflow** | None (no storage provider, no approvals) | Everything | New shared services | **N** |
| **Admissions, SIS profile, exams, finance, HR, library, research, placements, alumni, accreditation** | None | Everything | New domains per roadmap | **N** |
| **Frontend shell** | One React app, sidebar per role, admin area under `/admin`, history-API router, responsive | Experience-specific navigation driven by permissions | Navigation from a `/api/auth/me` capability summary; route groups per experience | **P** |
| **Home dashboard** | Renders `frontend/src/data/demo.ts` (fictional schedule, tasks, subjects) | Real data | Replace with real widgets (not part of M0.5) | **P** |
| **Production operations** | Docker Compose Postgres for dev; Windows start/stop scripts | Deployment manifests, backups, monitoring, secrets management | M12 | **?** |
| **Load/performance at university scale** | Not measured; RLS policies use `EXISTS` subqueries | Benchmarks at ~10⁴–10⁵ students | Verify in M1 with seeded volume | **?** |

## 3. Security controls that must be preserved

From `docs/security.md` and the migrations (verified in code):

1. Runtime role `opencampus_app` is not owner, not superuser, `NOBYPASSRLS`.
2. Tenant context is **transaction-local** (`set_config(..., true)`), re-applied
   after every `BEGIN`, empty → NULL → no rows.
3. Every tenant table: `institution_id NOT NULL`, RLS `ENABLE` + `FORCE`,
   composite FKs on `(institution_id, …)`, no DELETE grant where history
   matters, isolation tests with deliberately missing filters.
4. Request bodies never carry `institution_id`; foreign ids answer 404.
5. Tokens (refresh, reset, invitation, calendar feed) stored only as hashes.
6. Rate limits on authentication, AI, community posting and calendar.
7. Outbox notifications: never block requests, log only ids and error class.

## 4. Known documentation drift

`docs/security.md` → "Known gaps" still lists "No email verification,
password reset or MFA" and "No audit log". Password reset exists (CP-M3.2);
`membership_events` provides partial audit. Left unchanged in M0.5 (outside
scope); correct it in M1 when the audit service lands.

## 5. Summary of gaps

1. **No organisational hierarchy** — everything is institution-wide.
2. **Coarse, unscoped roles** — `college_admin` is effectively an operational
   super-admin inside the tenant.
3. **Academic periods and rules are strings and constants**, not versioned
   configuration; no regulations, grading scales or curriculum versions.
4. **Course/subject naming is college-shaped** and subjects cannot be shared
   across programmes.
5. **No student lifecycle beyond enrolment**: no applicant, admission,
   profile, progression or graduation.
6. **No general audit log, workflow engine, document storage or reporting**.
7. **Background processing is in-process** — adequate today, not for
   result processing or bulk imports.
8. **No MFA** — required before privileged staff roles are introduced.

Reusable foundations are strong: auth, tenancy, RLS discipline, composite
keys, append-only history, rate limiting, the outbox, permission-aware AI
retrieval and the derived calendar all carry forward unchanged.
