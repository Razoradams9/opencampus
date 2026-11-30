# OpenCampus University ERP — vision and principles

Status: **proposed architecture (M0.5)**. Nothing in this folder describes
functionality that exists unless [`current-state-audit.md`](current-state-audit.md)
says so. The current product is a single-tenant-per-institution *college*
academic platform; this folder describes how it becomes a university ERP
without being rebuilt.

## Documents in this set

| Document | Answers |
|---|---|
| [current-state-audit.md](current-state-audit.md) | What the repository actually contains today, what can be reused, what must change |
| [university-domain-model.md](university-domain-model.md) | Organisational hierarchy and the configurable academic model |
| [permission-architecture.md](permission-architecture.md) | Roles, organisational scope, delegation, separation of duties |
| [shared-services-architecture.md](shared-services-architecture.md) | Documents, workflows, audit, notifications, reporting |
| [database-architecture.md](database-architecture.md) | Bounded domains, entities, constraints, RLS and data classification |
| [system-architecture.md](system-architecture.md) | Modular monolith, module boundaries, APIs, clients, integrations |
| [university-erp-roadmap.md](university-erp-roadmap.md) | Phased backlog M0.5–M12 with dependencies and acceptance criteria |
| [risks-and-open-decisions.md](risks-and-open-decisions.md) | Assumptions, unresolved decisions, technical and regulatory risks |

## Milestone numbering (important)

The Git history already uses milestone labels **M0–M7** for the *college
platform* (for example `M4.1 courses and subjects`, `M7.3 calendar`). The
new roadmap re-uses the labels M1–M12 for *university ERP phases*. To avoid
confusion this folder writes the historical ones as **CP-M0 … CP-M7**
("college platform") and the new ones as **M0.5 … M12**. Existing docs
(`docs/academic.md`, `docs/security.md`, …) keep their original labels.

## Product scope

Target deployment: **one university** with several faculties/schools,
departments, programmes, regulations and curricula; students, faculty,
non-teaching staff and leadership. Eventual capability areas:

1. University governance
2. Admissions and applicant management
3. Student Information System (SIS)
4. Academic and curriculum management
5. Attendance and timetable
6. Examinations and evaluation
7. Fees and financial accounting
8. HR and payroll
9. Library and campus services
10. Research and innovation
11. Placements and alumni
12. Accreditation and institutional reporting
13. Workflow and document management
14. AI and institutional intelligence

Several of these (general-ledger accounting, statutory payroll, library
circulation) are mature product categories in their own right. For each, the
roadmap records a **build-vs-integrate decision** before implementation
(see [risks-and-open-decisions.md](risks-and-open-decisions.md)); the
architecture must allow either.

## Architectural principles

1. **Evolve, don't rebuild.** FastAPI, synchronous SQLAlchemy 2.0,
   PostgreSQL 16, Alembic, React 19 and the existing auth stack stay.
   Existing tables are extended and migrated with backfills; nothing is
   renamed or dropped casually.
2. **Modular monolith.** One deployable backend, one database, explicit
   module boundaries enforced in code review and by an import-rule test.
   No microservices or brokers without a demonstrated need
   ([system-architecture.md](system-architecture.md#why-a-modular-monolith)).
3. **The backend is the only authority.** Identity, tenant and scope come
   from the session; permissions are checked in services; the frontend only
   decides what to *show*.
4. **Two boundaries, two mechanisms.** The *institution* (tenant) boundary is
   enforced twice: application filters **and** PostgreSQL RLS (as today).
   *Organisational scope* (faculty, department, programme) is enforced in the
   service layer from time-bound role assignments, with RLS added only where
   a domain is sensitive enough to justify a second barrier (payroll,
   unpublished marks, finance) — see
   [permission-architecture.md](permission-architecture.md#how-scope-interacts-with-rls).
5. **No unrestricted operational super-admin.** Platform administration
   stays a CLI-granted flag. Inside the university, authority is a set of
   scoped, dated, audited role assignments; sensitive actions need explicit
   permissions and separation of duties.
6. **History is immutable where it matters.** Regulations, grading scales,
   curricula, published results, financial postings and audit events are
   versioned or append-only. Students keep the regulation of their admission
   cohort. Corrections are new records that reference what they correct.
7. **Configuration over hard-coding.** Credit systems, term structures,
   grading scales, passing and progression rules are data, versioned and
   approved, not code paths for one university.
8. **Regulatory frameworks are configuration and reporting targets, not
   claims.** NEP 2020, UGC, ABC/APAAR, CBCS, OBE, NAAC and NBA shape the data
   model; storing a field does not make the system compliant, and the
   product must never say it is without an external assessment.
9. **Smallest reusable shared service.** Audit, workflow, documents,
   notifications and reporting are built once, minimally, when the first
   real workflow needs them — not as a speculative framework.
10. **Same backend for every client.** Student, faculty, administration and
    executive experiences share one API, one identity system and one set of
    authorisation rules.
11. **Honest capability reporting.** Features are described as implemented
    only when they work end to end and are tested.

## What "done" looks like for M0.5

M0.5 is documentation and design only. It is complete when this folder
exists, matches the repository, its diagrams render, and the roadmap is
actionable enough to start M1 without re-deciding the foundations. No
application code or schema is changed by M0.5.
