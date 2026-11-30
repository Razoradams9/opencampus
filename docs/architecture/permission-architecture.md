# Permission architecture

Status: **proposed**. Authentication (Argon2id, JWT access token, rotating
refresh token, server-side sessions, CSRF) is **kept unchanged**. This
document redesigns *authorisation* only.

## 1. Today

- `memberships.role` ∈ {`student`, `faculty`, `college_admin`} — one role per
  person per institution, no scope, no dates.
- `users.is_platform_admin` — global flag, granted only by CLI.
- Services check `access.is_admin(tenant)` / `tenant.role == faculty` plus
  relationship facts (enrolment, active faculty assignment).
- `membership_events` records role and status changes.

Strength to keep: rules are already enforced **in services and SQL
conditions**, never in the frontend. Weakness: `college_admin` can do every
administrative thing in the institution — an operational super-admin.

## 2. Model

```mermaid
erDiagram
    USERS ||--o{ MEMBERSHIPS : "belongs to university as"
    MEMBERSHIPS ||--o{ ROLE_ASSIGNMENTS : "is granted"
    ROLES ||--o{ ROLE_ASSIGNMENTS : "granted via"
    ROLES ||--o{ ROLE_PERMISSIONS : bundles
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : "included in"
    ORG_UNITS ||--o{ ROLE_ASSIGNMENTS : "scope"
    ROLE_ASSIGNMENTS ||--o{ ROLE_ASSIGNMENTS : "delegated from"
    ROLE_ASSIGNMENTS ||--o{ AUDIT_EVENTS : "changes recorded"

    MEMBERSHIPS {
        uuid id PK
        string role "membership type: student, faculty, staff, college_admin (legacy)"
        string status
    }
    ROLES {
        uuid id PK
        string key UK
        string name
        bool is_system
        bool assignable_by_delegation
    }
    PERMISSIONS {
        string code PK "defined in code, synced by migration"
        string domain
        string sensitivity
    }
    ROLE_ASSIGNMENTS {
        uuid id PK
        uuid membership_id FK
        uuid role_id FK
        uuid org_unit_id FK "NULL = university-wide"
        bool include_descendants
        timestamptz valid_from
        timestamptz valid_to
        uuid granted_by FK
        uuid delegated_from_id FK
        string reason
        timestamptz revoked_at
    }
```

### Three layers

1. **Membership type** (existing column) answers "what kind of member is
   this?" — `student`, `faculty`, plus a new `staff` value for non-teaching
   staff. It gates *self-service* behaviour (a student sees their own
   records) and is not an administrative permission. `college_admin` remains
   readable for compatibility during migration (§7).
2. **Permissions** are fine-grained capabilities **defined in code**
   (a Python registry), mirrored into a `permissions` table by migration so
   roles can reference them. The database cannot invent a permission the
   code does not check. Naming: `<domain>.<resource>.<action>`, e.g.
   `org.unit.manage`, `academic.curriculum.approve`,
   `exam.marks.enter`, `exam.results.publish`, `finance.invoice.create`,
   `finance.refund.approve`, `hr.payroll.run`, `access.role.assign`.
   Each permission has a `sensitivity` (`normal`, `sensitive`, `critical`)
   that drives step-up authentication and audit detail.
3. **Roles** bundle permissions and are **granted with a scope and dates**.
   System roles ship as seed data (editable bundles, non-deletable keys);
   universities may define additional roles.

### Scope

A role assignment carries `org_unit_id` (NULL = university-wide) and
`include_descendants`. Effective scope for a permission = the union of
units from all **active** assignments (now ∈ [`valid_from`, `valid_to`),
not revoked) whose role contains that permission, expanded through
`org_unit_closure` when `include_descendants` is true.

Record-level scope comes from the record's owning unit:

| Record | Owning unit used for scope |
|---|---|
| Programme, regulation, curriculum | `courses.owning_unit_id` |
| Catalogue course, offering, section | `catalogue_courses.owning_unit_id` (offering unit for offerings) |
| Student academic record | programme's owning department |
| Staff record | primary `unit_appointments.org_unit_id` |
| Exam event, result batch | the programme or offering it belongs to; the examination unit for university-wide events |
| Financial document | the cost centre's org unit |

Relationship-based access (a faculty member grading *their* section, a
student reading *their* results) stays as today: computed from facts
(section instructor, own enrolment), not role assignments.

## 3. Role catalogue (initial system roles)

| Role | Typical scope | Can | Cannot (by design) |
|---|---|---|---|
| Student | self | own registrations, results, fees, requests | anything about others |
| Faculty | self + assigned sections | teach, mark internal assessment for own sections, view own section rosters | publish results, change curricula |
| Non-teaching staff | own unit | unit-specific tasks granted by additional roles | — |
| Head of Department | department (+ descendants) | manage department offerings, sections, instructor allocation, approve course registrations, view department reports | publish university results, finance postings |
| Dean | faculty (+ descendants) | faculty-level reports, approve curricula proposals forwarded by departments | edit marks, finance |
| Registrar / Registrar's office | university | admissions decisions, student record changes, programme enrolments, certificates (via workflow) | enter marks, post finance entries |
| Controller of Examinations & exam staff | examination unit; university-wide for exam permissions | exam scheduling, hall tickets, moderation, result processing; publishing needs a separate approver | finance records, curricula edits |
| Accounts / Finance staff | finance unit | invoices, receipts, refunds (approval separate), ledgers | marks, results, academic records |
| HR personnel | HR unit | staff records, leave, payroll runs (approval separate) | student academic or exam data |
| University administrator | university | configuration: org units, roles, reference data | read finance/payroll/marks by default; not a bypass |
| Executive leadership (VC, Pro-VC) | university | aggregated reports and dashboards | record-level edits by default |
| Platform administrator | platform (`users.is_platform_admin`) | create/suspend institutions, provision first administrators | operate inside a university's data as a normal path |

**No role contains every permission.** The university administrator
configures the system but holds no `exam.*`, `finance.*` or `hr.payroll.*`
permission unless explicitly granted — and such a grant is a separately
audited, dated assignment.

## 4. Delegation

- A holder of an assignment may delegate a role **only if** the role is
  `assignable_by_delegation` and they hold `access.role.delegate` for that
  scope.
- A delegated assignment references `delegated_from_id`, has a scope ⊆ the
  delegator's scope, `valid_to` ≤ the source's `valid_to`, and a maximum
  duration (configurable, e.g. 90 days).
- Revoking or expiring the source cascades: delegated assignments derived
  from it stop being effective (evaluated at check time, so no batch job is
  required for correctness).
- Delegated authority is recorded on every action taken under it (audit
  `via_assignment_id`).

## 5. Separation of duties

Rules are defined in code next to the permission registry:

1. **Maker–checker** for critical permissions: the same person cannot create
   and approve the same record (`finance.refund.approve` ≠ creator;
   `exam.results.publish` ≠ person who entered or moderated the marks;
   `hr.payroll.approve` ≠ payroll preparer). Enforced in the service and by
   the workflow engine (an approver cannot act on their own request).
2. **Incompatible permission sets**: certain combinations may not be held
   concurrently in the same scope (e.g. `exam.marks.enter` and
   `exam.results.publish`; `finance.payment.record` and
   `finance.reconciliation.approve`). `access.role.assign` rejects an
   assignment that would create a conflict unless an explicit, audited
   exception is approved through a workflow.
3. **Self-service exclusion**: staff cannot act administratively on their
   own records (own payroll, own child's admission) — checked by comparing
   subject and actor.

## 6. Enforcement

```mermaid
sequenceDiagram
    participant C as Client (any app)
    participant API as FastAPI route
    participant D as get_tenant (existing)
    participant AZ as authz.require(perm)
    participant S as Domain service
    participant DB as PostgreSQL (RLS)
    C->>API: request + bearer token
    API->>D: validate session, membership, set app.tenant_id / app.user_id
    D-->>API: TenantContext
    API->>AZ: require("exam.results.publish", unit_of(batch))
    AZ->>DB: active assignments ∩ role_permissions ∩ closure
    AZ-->>API: Grant(scope_units, via_assignment) or 403
    API->>S: call with Grant
    S->>S: separation-of-duties + relationship checks
    S->>DB: queries filtered by institution_id AND owning_unit_id IN scope
    S->>DB: insert audit_event (same transaction)
    DB-->>S: RLS: tenant boundary (+ capability policy on sensitive tables)
```

- `authz.require(permission, unit=None)` is a FastAPI dependency/helper that
  returns a **Grant** object (effective scope units, assignment used). Lists
  use `authz.scope(permission)` and filter `owning_unit_id IN (...)` in SQL;
  single records use `require(permission, unit=record.owning_unit_id)`.
- Effective permissions are computed per request (one query joining
  assignments, role_permissions and the closure table) and cached on the
  request's `TenantContext` — no cross-request cache, so revocation is
  immediate.
- Critical permissions require a session that completed **step-up MFA**
  within a configured window (MFA does not exist yet — roadmap M1).
- Denials return 403 with a stable code; record ids outside scope return 404
  (existing convention, avoids leaking existence).

### Backend authorisation is independent of navigation

The frontend receives a **capability summary** (`GET /api/auth/me` extended
with permission codes and scope labels) purely to decide which navigation
items and buttons to render. Hiding a button is cosmetic: every endpoint
re-checks the permission and scope. Tests call endpoints directly with
under-privileged users to prove it (the existing test suite already follows
this pattern).

## 7. Migration from the current roles

| Existing | Becomes |
|---|---|
| `student` membership | membership type `student` (unchanged) |
| `faculty` membership | membership type `faculty` (unchanged) |
| `college_admin` membership | membership type kept as `college_admin` **plus** a seeded `university_administrator` assignment (university scope). During M1 every `is_admin()` call is replaced by explicit `authz.require(...)` checks; afterwards `college_admin` only means "may manage memberships and roles" and the broad operational powers come from the assignment, which can then be split into narrower roles |
| `is_platform_admin` | unchanged |
| `faculty_assignments` | relationship fact (teaching), later `section_instructors` |

The migration is additive: no existing permission disappears until its
replacement check is in place and tested.

## 8. Audit of authorisation changes

Every create/revoke/expire of a role assignment, delegation, role
definition change or SoD exception writes an `audit_event`
(`access.role_assignment.created`, …) with actor, subject, role, scope,
dates, reason and the actor's own grant. `membership_events` continues for
membership type/status and is later expressed through the same audit
service. Role-assignment rows are never deleted (revocation sets
`revoked_at`), so "who could do what on date D" is answerable.

## How scope interacts with RLS

| Layer | Enforces | Mechanism |
|---|---|---|
| Tenant (institution) | Data never crosses universities | **RLS on every tenant table** (existing pattern) + application filter |
| Ownership (self-service) | A person's own private rows | RLS owner policies where the access pattern is "only the subject reads it" (existing: notifications, calendar feeds) — candidates: personal documents, payslips |
| Organisational scope | Department/faculty boundaries | **Application layer** (authz scope filters). Not in RLS by default: scope is dynamic (many dated assignments, delegation, descendants), and encoding it per row would require passing large scope sets into every transaction and complex policies on every table |
| Domain barrier | A bug in one domain cannot read another sensitive domain | **Capability-gated RLS** on sensitive tables: after `authz.require` succeeds, the service sets a transaction-local `app.capabilities` (e.g. `{payroll.read}`); policies require `app_has_capability('payroll.read') OR <owner condition>` in addition to the tenant check |

Capability policies are applied only to: payroll and salary data, unpublished
exam marks and moderation data, financial ledgers and payment records,
identity documents and health/disability data. Everything else relies on
tenant RLS + service scope, which is the current, tested pattern.
