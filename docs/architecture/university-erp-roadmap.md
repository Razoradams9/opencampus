# University ERP roadmap

Status: **proposed backlog**. Phase boundaries follow the requested
structure; the **execution order** is adjusted where dependencies require
it. Historical college-platform milestones are written CP-M*n*.

## 1. Dependencies and execution order

```mermaid
flowchart TD
    M05[M0.5 Architecture] --> M1[M1 Foundation & organisation<br/>org units, roles, authz, audit, MFA, workflow, jobs]
    M1 --> M3a[M3a Academic structure core<br/>terms, programmes, catalogue, regulations, curricula]
    M3a --> M2[M2 SIS & admissions]
    M2 --> M4[M4 Teaching, learning & progression]
    M3a --> M4
    M4 --> M5[M5 Examinations & evaluation]
    M3a --> M3b[M3b Curriculum management extras<br/>OBE, electives, curriculum revision workflow]
    M3b --> M5
    M2 --> M6[M6 Finance & accounting]
    M1 --> M7[M7 HR & workforce]
    M7 --> M6p[M6 payroll postings]
    M2 --> M8[M8 Student & campus services]
    M6 --> M8
    M5 --> M9[M9 Research, placement & alumni]
    M7 --> M9
    M5 --> M10[M10 Governance & accreditation]
    M6 --> M10
    M9 --> M10
    M1 -.incremental.-> M11[M11 AI & intelligence]
    M10 --> M12[M12 Production readiness & rollout]
```

**Recommended order:** M0.5 → M1 → **M3a** → M2 → M4 → M3b → M5 → M6 →
M7 → M8 → M9 → M10 → M12, with M11 delivered incrementally once the read
services it depends on exist. Reason for moving M3a before M2: admissions
admit applicants *into a programme under a regulation for a term*; those
must exist first. M7 (HR) can run in parallel with M5/M6 if staffing allows;
payroll postings into Finance wait for M6's ledger decision.

## 2. Reusable college-platform features

| Existing (CP) | Reused in |
|---|---|
| Auth, sessions, password reset, rate limiting | everywhere (unchanged) |
| Tenancy, RLS discipline, composite FKs, DB roles | every new table |
| Invitations (hashed tokens) | staff onboarding (M1), applicant → student conversion (M2) |
| `membership_events` | precedent for `audit_events` (M1) |
| Courses/subjects | backfilled into programmes/catalogue (M3a) |
| Enrolments | backfilled into programme enrolments + term registrations (M2) |
| Rooms, faculty assignments, sessions, overlap detection | sections and timetable (M4) |
| Resources, assignments, submissions, grades | teaching & internal assessment (M4/M5) |
| Announcements, communities | org-unit audiences (M1/M4) |
| Notifications outbox, preferences, sweeper | all domains; deliveries table (M1) |
| Calendar derivation, ICS, feed tokens | academic calendar events, exam schedules (M3a/M5) |
| AI provider abstraction, permission-aware retrieval | M11 |
| Admin area | split into scoped admin areas (M1+) |

## 3. Phases

Every phase shares these **standing acceptance criteria**: migrations
upgrade, downgrade and `alembic check` cleanly; every new tenant table has
RLS + isolation tests; every new endpoint has permission/scope denial
tests; audit events exist for every state-changing administrative action;
full test suite and frontend build pass; documentation updated; nothing
described as working unless it works end to end.

### M0.5 — University architecture & domain expansion *(this milestone)*
- **Objectives:** audit, target architecture, roadmap.
- **Deliverables:** `docs/architecture/*`. No code or schema change.
- **Acceptance:** documents exist, match the repository, diagrams render.

### M1 — University foundation and organisation
- **Objectives:** organisational hierarchy, scoped authorisation, audit,
  MFA, the minimal workflow engine and durable jobs — the base every later
  phase needs.
- **Modules:** `organisation`, `access`, `platform/audit`, `platform/authz`,
  `platform/workflow`, `platform/jobs`, MFA in auth.
- **Dependencies:** M0.5.
- **Database:** `org_units`, `org_unit_closure`, `org_unit_events`,
  `unit_appointments`, `unit_heads`, `staff_profiles`, `roles`,
  `permissions`, `role_permissions`, `role_assignments`, `sod_exceptions`,
  `audit_events`, `approval_*`, `jobs`, `notification_deliveries`,
  `mfa_factors`; `memberships.role` + `staff`; `courses.owning_unit_id`
  (backfilled to a default unit).
- **API:** `/api/org/*`, `/api/access/*`, `/api/audit` (scoped read),
  `/api/approvals/*` (my pending approvals, act), `/api/auth/me` capability
  summary, MFA enrolment/verification.
- **Frontend:** org-unit tree admin, staff placement, role assignment UI
  with scope and dates, approvals inbox, capability-driven navigation,
  scope switcher, MFA setup.
- **Security:** replace every `is_admin()` check with explicit permissions
  (tracked list); `college_admin` → seeded university-administrator
  assignment; SoD rules; step-up MFA for critical permissions; correct the
  stale "Known gaps" in `docs/security.md`.
- **Acceptance:** a HoD assignment on Dept. A grants access to A's
  programmes and not B's; expired/revoked/delegated assignments behave as
  specified; no role holds every permission; every role change audited;
  existing CP features behave identically for existing users.
- **Testing:** permission matrix tests per endpoint, delegation and expiry
  tests (time-travel fixture), SoD tests, closure-table integrity tests,
  migration backfill test on a copy of seeded data, performance check of the
  authz query with 10⁴ assignments.

### M3a — Academic structure core *(executed before M2)*
- **Objectives:** configurable academic structure without results yet.
- **Modules:** `academic` (programmes, terms, catalogue, regulations,
  grading scales, curricula, prerequisites, exit qualifications) and the
  first version of the `regulation_engine` (validation only).
- **Dependencies:** M1 (org units, authz, workflow for approvals).
- **Database:** `academic_years`, `academic_terms`,
  `academic_calendar_events`, `catalogue_courses` (+versions),
  `regulations`, `grading_scales`, `grade_bands`, `curriculum_versions`,
  `curriculum_items`, `elective_baskets`, `prerequisites`,
  `exit_qualifications`; backfill terms from CP strings and subjects into
  catalogue + legacy curricula.
- **API:** `/api/academic/programmes|terms|catalogue|regulations|curricula`;
  CP `/api/academic/courses` kept as compatibility.
- **Frontend:** programme and catalogue management per department,
  regulation and curriculum editors with draft/approve/freeze, academic
  calendar.
- **Security:** department-scoped catalogue edits; university-level
  regulation approval through workflow; frozen records immutable.
- **Acceptance:** two programmes with different term structures and
  grading scales coexist; freezing a regulation blocks edits at the database
  level; a new regulation does not change existing cohorts; CP timetable,
  coursework and calendar still work after the term backfill.
- **Testing:** immutability trigger tests, backfill tests including
  unmatched period strings, regulation schema validation tests,
  prerequisite cycle detection.

### M2 — Student Information System and admissions
- **Objectives:** applicant to enrolled student; authoritative student
  record.
- **Modules:** `admissions`, `sis`, `platform/documents` (+ storage provider).
- **Dependencies:** M1, M3a; storage provider decision.
- **Database:** applicants, applications, rounds, merit lists, offers;
  `student_records`, `programme_enrolments`, `term_registrations`,
  `student_status_events`, `credit_transfers`; `documents`,
  `document_versions`; backfill CP `enrolments`.
- **API:** applicant portal endpoints, admissions staff endpoints, `/api/sis/*`.
- **Frontend:** application form and status, admissions review queues,
  student record views (scoped), student self-service profile.
- **Security:** personal-data classification and masking, applicant
  identity model, document access policies, DPDP considerations reviewed
  by the university.
- **Acceptance:** an admitted applicant becomes a student with a roll
  number, cohort, regulation and curriculum version fixed; registrar staff
  in scope can view/update, others cannot; documents served only through
  authorised endpoints.
- **Testing:** lifecycle tests (offer → acceptance → enrolment), document
  access tests, masking tests, backfill tests.

### M4 — Teaching, learning and student progression
- **Objectives:** sections, registration, attendance, progression decisions.
- **Modules:** `teaching`, CP coursework (re-pointed to sections).
- **Dependencies:** M2, M3a.
- **Database:** `course_offerings`, `class_sections`, `section_instructors`,
  `course_registrations`, `attendance_records`, `attendance_condonations`,
  `academic_standing`; `class_sessions.section_id` backfill.
- **API:** `/api/teaching/*`, registration windows, attendance capture and
  correction, progression proposals.
- **Frontend:** faculty `/teach` experience (rosters, attendance, coursework),
  student course registration, HoD section planning.
- **Security:** instructor relationship rules, attendance corrections
  audited with reason, registration approvals scoped to department.
- **Acceptance:** students register within credit limits and prerequisites
  of *their* regulation; attendance feeds exam eligibility; CP pages keep
  working on sections.
- **Testing:** registration rule tests per regulation, concurrency tests on
  section capacity, attendance correction audit tests.

### M3b — Curriculum management extensions
- **Objectives:** OBE and curriculum revision process.
- **Database:** `programme_outcomes`, `course_outcomes`, `co_po_mappings`,
  assessment-item CO tags; curriculum revision workflow.
- **Acceptance:** CO–PO matrices per curriculum version; revisions create
  new versions via approval; attainment calculation available once M5 marks
  exist (documented as computed, not certified).

### M5 — Examination and evaluation
- **Objectives:** exam events, marks, moderation, results, revaluation,
  supplementary exams, grade cards.
- **Modules:** `exams`, regulation engine (evaluation).
- **Dependencies:** M4 (eligibility), M3a/M3b (rules, components).
- **Database:** assessment components, exam events/schedules/registrations,
  hall tickets, `mark_entries`, moderation, result batches, results,
  revaluation and grade-change requests.
- **API:** `/api/exams/*`, `/api/exams/me`.
- **Frontend:** exam office console, marks entry, moderation, result review
  and publication, student results and revaluation requests.
- **Security:** capability RLS on unpublished marks, maker–checker
  publication, immutable published batches, question papers restricted.
- **Acceptance:** SGPA/CGPA computed per the student's frozen grading scale;
  published results cannot be edited, only corrected through an approved
  grade change that is audited; finance staff cannot read unpublished marks
  even via a buggy endpoint (capability policy test).
- **Testing:** golden-file tests for result computation across two
  regulations, SoD tests, RLS capability tests, load test for result
  publication day.

### M6 — Finance and accounting
- **Objectives:** fee structures, invoicing, payments, refunds,
  scholarships; ledger *or* export (decision first).
- **Dependencies:** M2; payment gateway and GL decisions.
- **Database:** fee structures/heads, invoices, payments, allocations,
  refunds, concessions, cost centres, ledger tables or export batches.
- **API:** `/api/finance/*`, `/api/finance/me`, gateway webhooks.
- **Frontend:** finance console, student fee page and receipts.
- **Security:** capability RLS, immutable postings, idempotent webhooks,
  maker–checker refunds, MFA for finance roles.
- **Acceptance:** balanced journals (if built in), reconciliation report,
  no float arithmetic, receipts as documents.
- **Testing:** money arithmetic property tests, idempotency tests,
  reconciliation tests.

### M7 — HR and workforce
- **Objectives:** employee records, contracts, leave, workload; payroll
  (build-vs-integrate decision first).
- **Dependencies:** M1 (appointments), M6 for payroll postings.
- **Database:** employees, contracts, designations, leave, workload,
  payroll periods/runs/payslips.
- **Frontend:** HR console, employee self-service (leave, payslips).
- **Security:** payroll capability RLS, own-payslip owner policy, SoD on
  payroll approval.
- **Acceptance:** leave approvals via workflow; payroll runs immutable after
  approval; HR cannot read exam data.

### M8 — Student and campus services
- **Objectives:** service requests (certificates, ID cards), hostels,
  transport, grievances, library (native or integrated).
- **Dependencies:** M2, M6 (fees/fines), workflow, documents.
- **Acceptance:** each service unit sees only its requests; certificates
  issued via workflow with verifiable documents.

### M9 — Research, placement and alumni
- **Objectives:** projects, grants, publications; placement drives and
  offers; consent-based alumni records.
- **Dependencies:** M5 (academic standing for eligibility), M7, M6 (grant
  budgets).
- **Acceptance:** placement eligibility derived from results; alumni data
  only with recorded consent.

### M10 — Governance and accreditation
- **Objectives:** committees, resolutions, policies; NAAC/NBA datasets with
  provenance; IQAC workflows.
- **Dependencies:** read services of M2–M9.
- **Acceptance:** every reported metric traceable to source records and a
  term; no compliance or score claims in the UI.

### M11 — AI and institutional intelligence
- **Objectives:** extend the existing assistant and analytics to staff use
  cases (report explanations, at-risk indicators, document search) through
  scoped read services.
- **Dependencies:** relevant read services; AI context policy.
- **Security:** data-class allowlist per feature, no personal/sensitive
  classes sent to providers without an explicit institutional decision,
  usage logging, human review for any decision-support output.
- **Acceptance:** AI answers cite sources the user may see; refusals and
  unavailability handled honestly (existing behaviour).

### M12 — Production readiness and institutional rollout
- **Objectives:** deployment, backups/PITR, monitoring, security review and
  penetration test, data migration from legacy systems, training, rollout
  per faculty.
- **Acceptance:** restore drill passes; load test at expected peaks;
  external security assessment findings resolved; runbooks exist.

## 4. Immediate next steps (start of M1)

1. Decide the open items marked *blocking M1* in
   [risks-and-open-decisions.md](risks-and-open-decisions.md).
2. Write the permission registry and the `is_admin()` replacement list.
3. Implement `org_units` + closure + default-unit backfill.
4. Implement `role_assignments` + `authz` + audit, then migrate CP checks.
