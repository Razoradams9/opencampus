# Database architecture

Status: **proposed**. One PostgreSQL 16 database, one schema (`public`) for
now, migrated by Alembic as `opencampus_owner`, accessed at runtime as
`opencampus_app` (`NOBYPASSRLS`). Conventions below are the ones the
existing tables already follow.

## 1. Conventions (carried forward)

1. UUID primary keys (`gen_random_uuid()`).
2. Every university-owned table: `institution_id NOT NULL`, RLS `ENABLE` +
   `FORCE`, tenant policies via `app_current_tenant()`, isolation tests.
3. Each referenceable table exposes `UNIQUE (institution_id, id)`; all
   references are composite `(institution_id, x_id)` FKs with `ON DELETE
   RESTRICT`. Where a child must match a parent's parent (e.g. subject ∈
   course), a wider composite key is used, as `subjects` already does.
4. No DELETE grant on records with history. Lifecycle via `status` and
   timestamps; append-only tables get `SELECT, INSERT` only.
5. Timestamps `timestamptz`; dates that are calendar dates (`valid_from`,
   term dates) are `date`; local-time semantics use the institution
   timezone, as the calendar module already does.
6. Request bodies never carry `institution_id`; foreign ids → 404.
7. Enumerations as PostgreSQL enums for closed sets; configurable lists
   (categories, document types, designations) as reference tables per
   institution.
8. Effective-dated rows: `valid_from date NOT NULL`, `valid_to date NULL`
   with `CHECK (valid_to IS NULL OR valid_to > valid_from)` and, where
   overlap must be impossible, an exclusion constraint
   (`EXCLUDE USING gist (... WITH =, daterange(valid_from, valid_to) WITH &&)`,
   requires `btree_gist`).
9. Immutable versions: frozen rows are protected by a `BEFORE UPDATE`
   trigger raising an error when `frozen_at IS NOT NULL` (owner-defined,
   applies to the runtime role).

## 2. Bounded domains

Each domain is a module (see [system-architecture.md](system-architecture.md)).
"Owns" = only this module writes these tables; others read through its
service interface.

### 2.1 Identity and access
| | |
|---|---|
| Entities | `users`, `auth_sessions`, `refresh_tokens`, `password_reset_tokens`, `rate_limit_buckets` *(existing)*; `memberships` *(existing, gains `staff` type)*; `roles`, `permissions`, `role_permissions`, `role_assignments`, `sod_exceptions`, `mfa_factors` (new) |
| Relationships | user 1–n membership; membership 1–n role_assignment; role n–n permission; assignment → org_unit (scope) |
| Ownership | Identity module |
| Permission boundary | `access.role.assign`, `access.role.delegate`, `access.role.define`; platform flag CLI-only |
| Critical constraints | assignment scope unit in same institution (composite FK); delegated scope ⊆ source (service); no overlapping identical active assignments (exclusion constraint); assignments never deleted |
| API | `/api/auth/*` (existing), `/api/access/roles`, `/api/access/assignments`, `/api/auth/me` capability summary |
| Depends on | Organisation (scope units), Audit |

### 2.2 University organisation
| | |
|---|---|
| Entities | `org_units`, `org_unit_closure`, `org_unit_events`, `unit_appointments`, `unit_heads`, `staff_profiles` |
| Ownership | Organisation module |
| Permission boundary | `org.unit.manage` (structure), `org.appointment.manage` (placements), `org.head.assign` |
| Critical constraints | parent in same institution; no cycles (service + closure check); allowed parent kinds (service); one active head per unit and office (exclusion constraint); closure rows written in the same transaction as structure changes |
| API | `/api/org/units`, `/api/org/units/{id}/tree`, `/api/org/appointments` |
| Depends on | Identity, Audit |

### 2.3 Academic structure
| | |
|---|---|
| Entities | `courses` *(existing → programmes; + `owning_unit_id`, `qualification_level`, `degree_type`)*, `subjects` *(existing, compatibility)*, `academic_years`, `academic_terms`, `academic_calendar_events`, `catalogue_courses` (+ versions), `regulations`, `grading_scales`, `grade_bands`, `curriculum_versions`, `curriculum_items`, `elective_baskets`, `prerequisites`, `exit_qualifications`, `programme_outcomes`, `course_outcomes`, `co_po_mappings` |
| Ownership | Academic module |
| Permission boundary | `academic.programme.manage`, `academic.catalogue.manage` (department scope), `academic.curriculum.propose` / `.approve`, `academic.regulation.approve` (university), `academic.calendar.manage` |
| Critical constraints | frozen regulations/curricula/grading scales immutable (trigger); curriculum item credits snapshotted; term dates non-overlapping within a year per term type; programme owning unit must be academic kind (service) |
| API | `/api/academic/programmes`, `/terms`, `/catalogue`, `/regulations`, `/curricula` (existing `/api/academic/courses` stays as a compatibility API) |
| Depends on | Organisation, Workflow (approvals), Documents (syllabi) |

### 2.4 Student lifecycle (admissions + SIS)
| | |
|---|---|
| Entities | `applicants`, `applications`, `application_documents` (→ documents), `admission_rounds`, `merit_lists`, `admission_offers`; `student_records` (profile: legal name, DOB, category, APAAR/ABC id, guardian, addresses), `programme_enrolments` (cohort, regulation, curriculum version, roll number, status), `term_registrations`, `course_registrations`, `academic_standing`, `credit_transfers`, `student_status_events`, `certificates_issued` |
| Ownership | Admissions module (applicants→offers), SIS module (from enrolment on) |
| Permission boundary | `admissions.application.review`, `admissions.offer.issue`; `sis.record.read` / `.update` (programme scope), `sis.status.change`; students: self only |
| Critical constraints | one active programme enrolment per student per programme; roll number unique per institution; regulation fixed at enrolment (changes only via workflow); registrations reference sections of the student's term; existing `enrolments` rows backfilled into `programme_enrolments` + `term_registrations` |
| API | `/api/admissions/*` (applicant portal + staff), `/api/sis/students`, `/api/sis/me` |
| Depends on | Academic structure, Documents, Workflow, Finance (fee hooks), Notifications |

### 2.5 Teaching and learning
| | |
|---|---|
| Entities | `course_offerings`, `class_sections`, `section_instructors`, `rooms`, `class_sessions` *(existing; + `section_id`)*, `attendance_records`, `attendance_condonations`, `learning_resources`, `assignments`, `submissions`, `submission_grades`, `announcements` *(existing)*, `communities` etc. *(existing)* |
| Ownership | Teaching module (sections, timetable, attendance); Coursework module (existing CP code) |
| Permission boundary | relationship-based for instructors (own sections); `teaching.section.manage` (department); `teaching.attendance.correct` (sensitive, audited) |
| Critical constraints | session ↔ section ↔ offering in same institution; instructor/room overlap (existing logic); attendance one row per student per session; corrections append-only with reason |
| API | `/api/teaching/sections`, `/api/teaching/attendance`, existing `/api/academic/*` coursework routes |
| Depends on | Academic structure, SIS (registrations) |

### 2.6 Examination and evaluation
| | |
|---|---|
| Entities | `assessment_components` (per curriculum item: internal/external, weight, max marks, min pass), `exam_events` (term, type: regular/supplementary/special), `exam_schedules`, `exam_registrations` (eligibility snapshot), `hall_tickets`, `mark_entries` (append-only versions), `moderation_records`, `result_batches`, `results` (per student per course: marks, grade, grade point, scale version, rule version), `revaluation_requests`, `grade_change_requests` |
| Ownership | Examinations module |
| Permission boundary | `exam.schedule.manage`, `exam.marks.enter` (relationship or exam staff), `exam.marks.moderate`, `exam.results.process`, `exam.results.publish` (maker–checker), `exam.revaluation.decide`; **capability RLS** on unpublished marks |
| Critical constraints | marks immutable once a batch is published (trigger); every result stores grading scale + regulation version; corrections only via grade-change workflow producing new rows; publication timestamps; students read only published results |
| API | `/api/exams/events`, `/api/exams/marks`, `/api/exams/results`, `/api/exams/me` |
| Depends on | Academic structure (regulation engine), SIS, Teaching (attendance eligibility, internal marks), Workflow, Documents (grade cards) |

### 2.7 Finance and accounting
| | |
|---|---|
| Entities | `fee_structures` (programme × cohort × term, versioned), `fee_heads`, `student_invoices`, `invoice_lines`, `payments`, `payment_allocations`, `refunds`, `concessions`/`scholarships`, `cost_centres` (→ org_units), and **either** `ledger_accounts`/`journal_entries`/`journal_lines` **or** an export to an external accounting system (decision pending) |
| Ownership | Finance module |
| Permission boundary | `finance.fee_structure.manage`, `finance.invoice.create`, `finance.payment.record`, `finance.refund.request` / `.approve`, `finance.reports.read`; **capability RLS** on payments and ledgers |
| Critical constraints | money as `numeric(14,2)` + currency code, never float; journals balanced (deferred constraint trigger: Σdebit = Σcredit per entry); posted entries immutable, reversals only; idempotency keys on payment callbacks; invoice numbers gap-free per series (sequence table with locking) |
| API | `/api/finance/*`, `/api/finance/me` (student fees), payment-gateway webhooks (when chosen) |
| Depends on | SIS, Organisation (cost centres), Workflow, Documents (receipts) |

### 2.8 Human resources
| | |
|---|---|
| Entities | `employees` (→ membership + staff_profile), `employment_contracts`, `designations`, `leave_types`, `leave_balances`, `leave_requests`, `workload_allocations`, `payroll_periods`, `payroll_runs`, `payslips`, `salary_components` |
| Ownership | HR module |
| Permission boundary | `hr.employee.manage`, `hr.leave.approve` (relationship: reporting manager, or scope), `hr.payroll.prepare` / `.approve`; **capability RLS** on payroll and salary; employees read own payslips (owner policy) |
| Critical constraints | payroll runs immutable once approved; payslip = snapshot of components; contracts effective-dated without overlap |
| API | `/api/hr/*`, `/api/hr/me` |
| Depends on | Organisation, Finance (payroll postings), Workflow, Documents |

### 2.9 Research and innovation
Entities: `research_projects`, `grants`, `project_members`, `publications`,
`patents`, `ethics_approvals`. Boundary: `research.project.manage` (unit
scope), PIs relationship-based. Constraints: grant budgets via Finance cost
centres. Depends on Organisation, Finance, Documents, Workflow.

### 2.10 Student and campus services
Entities: library (`library_items`, `loans`, `fines` — or integration with a
library system), `hostels`, `rooms_allocated`, `transport_routes`,
`service_requests` (bonafide certificate, ID card), `grievances`.
Boundary per service unit scope. Depends on SIS, Finance (fines/fees),
Workflow, Documents.

### 2.11 Placements and alumni (with research in roadmap M9)
Entities: `employers`, `placement_drives`, `drive_applications`, `offers`,
`alumni_profiles` (consent-based), `alumni_engagements`. Depends on SIS
(eligibility from academic standing), Documents.

### 2.12 Governance and accreditation
Entities: `committees`, `committee_memberships`, `meetings`, `resolutions`,
`policies` (documents), `accreditation_cycles`, `criteria_metrics`,
`metric_values` (computed with provenance), `evidence_links` (→ documents).
Boundary: `governance.*`, `accreditation.*` (IQAC role). Depends on every
domain's read services (reports), Documents, Workflow.

### 2.13 Shared platform services
`audit_events`, `approval_requests`, `approval_steps`, `approval_actions`,
`documents`, `document_versions`, `document_access_grants`,
`notification_events` / `notifications` / `notification_preferences`
*(existing)*, `notification_deliveries`, `jobs`, `export_jobs`,
`calendar_feeds` *(existing)*. See [shared-services-architecture.md](shared-services-architecture.md).

### 2.14 AI and intelligence
`ai_conversations`, `ai_messages` *(existing)*; later `ai_usage` (tokens per
user/unit), `ai_context_policies` (which data classes each feature may
send to a provider). AI never queries tables directly: it calls domain read
services with the user's `Grant`. Depends on all read services; never
writes domain data.

## 3. Domain map

```mermaid
flowchart LR
    IA[Identity & access] --> ORG[Organisation]
    ORG --> ACA[Academic structure]
    ACA --> SIS[Admissions & SIS]
    SIS --> TL[Teaching & learning]
    ACA --> TL
    TL --> EX[Examinations]
    SIS --> EX
    SIS --> FIN[Finance]
    ORG --> HR[HR]
    HR --> FIN
    SIS --> SVC[Campus services]
    SIS --> PLA[Placements & alumni]
    ORG --> RES[Research]
    RES --> FIN
    EX --> GOV[Governance & accreditation]
    FIN --> GOV
    HR --> GOV
    RES --> GOV
    PLA --> GOV
    PS[(Shared services:<br/>audit, workflow, documents,<br/>notifications, reporting, jobs)] -.used by all.- ACA
    AI[AI & intelligence] -.reads via services.-> SIS
    AI -.-> TL
    AI -.-> EX
```

## 4. Required structural changes to existing tables (proposed, not applied)

| Change | Migration approach | Risk |
|---|---|---|
| `courses.owning_unit_id` | 1) create `org_units`; 2) seed one default academic unit per institution ("Unassigned department"); 3) add nullable column, backfill to default; 4) set `NOT NULL` + composite FK; 5) admins re-home programmes | Low; additive |
| Structured terms | create `academic_years`/`academic_terms`; backfill one row per distinct (`academic_year`, `academic_period`) found in `enrolments`, `faculty_assignments` and `institutions.current_*`; add nullable `term_id` to those tables, backfill by string match, then `NOT NULL`; keep string columns read-only for one release, then drop | Medium: free-text periods may be inconsistent ("Sem 1" vs "Semester 1") — the backfill must report unmatched values for manual mapping |
| Catalogue courses | create `catalogue_courses`; for every `subjects` row create a catalogue course (owner = programme's unit) and a curriculum item in a generated "legacy" curriculum version; add `subjects.catalogue_course_id` | Medium: duplicate subjects across programmes (same code) stay separate until merged deliberately |
| Sections | create `course_offerings`/`class_sections`; one default section per (subject, term) found in `faculty_assignments`; add nullable `class_sessions.section_id`, backfill | Medium |
| Programme enrolments | create `programme_enrolments` + `term_registrations`; backfill from `enrolments` (regulation = a generated "legacy" regulation per programme) | Medium: legacy regulation has no rules until the university configures one; exams cannot run on legacy regulations |
| `memberships.role` gains `staff` | `ALTER TYPE ... ADD VALUE` (non-transactional in older PG; fine in 16 within its own migration) | Low |
| Announcement audiences | add `org_unit` audience + `org_unit_id` column; extend CHECK | Low |

All steps are additive first, enforced later, with backfill reports. No
table is renamed; CP APIs keep working until their consumers move.

## 5. RLS strategy by access pattern

| Pattern | Tables (examples) | Policy |
|---|---|---|
| Global registry | `users`, `institutions`, `permissions` | No RLS; reachable only through owning services (existing rationale) |
| Pre-auth lookup by hash | `auth_sessions`, `refresh_tokens`, `password_reset_tokens`, `calendar_feeds` (by-token branch) | No RLS or token-hash policy (existing) |
| Tenant-shared reference & operational data | org units, programmes, catalogue, terms, sections, timetable, announcements | Tenant policy (SELECT/INSERT/UPDATE), no DELETE |
| Append-only history | `audit_events`, `approval_actions`, `submissions`, `mark_entries`, `journal_lines` | Tenant policy; grants `SELECT, INSERT` only |
| Owner-private | `notifications`, `calendar_feeds`, `ai_conversations`, payslips | Tenant **and** `user_id = app_current_user()` (existing pattern) |
| Sensitive domain | unpublished marks, payments, ledgers, payroll, identity documents, health data | Tenant **and** (`app_has_capability('<domain>.read')` OR owner condition) |

Organisational scope (department/faculty) is enforced in services, not RLS
— rationale in [permission-architecture.md](permission-architecture.md#how-scope-interacts-with-rls).

## 6. Sensitive data classes

| Class | Examples | Controls |
|---|---|---|
| **Authentication data** | password hashes, refresh/reset/invite/feed token hashes, MFA secrets | Existing: hashes only, never logged or returned; MFA secrets encrypted at rest (application-level key) |
| **Student personal records** | DOB, category/caste, disability, guardian contacts, addresses, APAAR id, photos | Programme-scoped `sis.record.read`; field-level masking in lists; never sent to AI providers; DPDP Act 2023 obligations (consent/notice, purpose limitation) to be assessed by the university |
| **Examination records** | marks before publication, moderation, question papers | Capability RLS; append-only marks; maker–checker publication; question papers as `restricted` documents with access windows |
| **Financial records** | payments, refunds, bank details, ledgers | Capability RLS; immutable postings; bank details masked; payment-gateway secrets in environment, not DB |
| **Payroll** | salaries, deductions, tax ids, bank accounts | Capability RLS + owner policy for own payslip; HR/payroll staff only; never in reports below aggregate level |
| **Research information** | unpublished results, IP, ethics files | Project-member and unit scope; `confidential` documents |
| **Health / counselling** | medical certificates, counselling notes | `restricted`; explicit grants only; excluded from exports and AI |

## 7. Threat considerations

| Threat | Mitigation |
|---|---|
| Cross-university data leak | Tenant RLS + composite FKs + isolation tests (existing) |
| Cross-department overreach by staff | Scoped permissions, 404 for out-of-scope ids, scope-filter tests per endpoint |
| Insider changes marks or finance records | Append-only tables, frozen batches, maker–checker, audit with reason, capability RLS so one domain's code path cannot touch another's tables |
| Privilege creep over years | Dated assignments with expiry, periodic access review report (who holds what), audit of grants |
| Compromised admin account | MFA + step-up for critical permissions, short session lifetime for privileged sessions, session revocation (existing) |
| Bulk exfiltration through exports/reports | Export permission separate from read, audit of exports, small-cell suppression, rate limits on export creation |
| Prompt injection / data leakage via AI | Existing untrusted-data framing; AI uses scoped read services; data-class allowlist excludes personal/sensitive classes from provider calls |
| Tampering with history | No DELETE grants, triggers on frozen rows, `audit_events` append-only; database owner credentials only used by migrations |
| Payment fraud / replay | Idempotency keys, signature verification on gateway callbacks, reconciliation workflow |
| Mass-assignment of scope or tenant | Bodies never carry `institution_id`; scope derived from records, not client input (existing convention) |
