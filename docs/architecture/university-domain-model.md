# University domain model

Status: **proposed**. Entities below that already exist are marked
*(existing)*; everything else is new. Column lists are indicative, not final
DDL; [database-architecture.md](database-architecture.md) covers constraints
and migration mechanics.

## 1. Organisational architecture

### Decision: one university = one institution (tenant)

The existing `institutions` row **is** the university. No `universities`
table is introduced: it would duplicate the tenant root and force a
migration of every `institution_id` FK for no gain. Multi-university hosting
stays possible because the tenant model already supports many institutions.

### Decision: one `org_units` table for academic and administrative units

Faculties, schools, departments, centres, the examination authority, finance,
HR, the registrar's office and service units are all **organisational
units** with a `kind`. They share the needs that matter for authorisation
(hierarchy, head, staff, scope) but not academic behaviour. Academic
behaviour is attached by *other* tables (`courses.owning_unit_id`,
`catalogue_courses.owning_unit_id`), so an administrative unit never needs
fake academic columns.

```
University (institution, tenant root)
 ├── Central administration (kind=administrative): Registrar, VC office
 ├── Faculty of Engineering (kind=faculty)
 │    ├── Dept. of Computer Science (kind=department)
 │    │    └── programmes, catalogue courses, sections (owned via FKs)
 │    └── Dept. of Mechanical Engineering
 ├── School of Humanities (kind=school)
 │    └── Dept. of English
 ├── Controller of Examinations (kind=examination)
 ├── Finance & Accounts (kind=finance)
 ├── Human Resources (kind=hr)
 ├── Research & Innovation (kind=research)
 └── University Services (kind=service): Library, Hostels, Placement cell
```

`kind` values (initial): `faculty`, `school`, `department`, `centre`,
`administrative`, `examination`, `finance`, `hr`, `research`, `service`.
Allowed parent kinds are validated in the service (for example a
`department` sits under a `faculty`, `school` or the root; an academic
programme may be owned only by a `department` or `centre`). Rules live in
code, not a configurable meta-model, to avoid hierarchy over-engineering.

### Effective dating and history

- `org_units` carries `valid_from` / `valid_to` and `status`
  (`active`, `merged`, `closed`). Units are never deleted; renames and
  re-parenting are recorded in `org_unit_events` (append-only) and in the
  audit log.
- A department moving to another faculty is a re-parent with an event; past
  reports keep the original attribution because facts (results, payments)
  record the **unit at the time** (`owning_unit_id` snapshot) where it
  matters for reporting.
- Hierarchy queries use a closure table `org_unit_closure (ancestor_id,
  descendant_id, depth)` maintained by the service in the same transaction
  as structural changes. Depth is shallow (≤ 4–5 levels); the closure table
  makes "everything under this faculty" a single indexed join and is easy to
  use in RLS if needed. (`ltree` is the alternative — open decision.)

### Staff placement, heads and delegated authority

| Entity | Meaning |
|---|---|
| `staff_profiles` | One per staff membership: employee number, category (`teaching`, `non_teaching`), designation. HR details live in the HR domain (M7) |
| `unit_appointments` | membership ↔ org unit, appointment type (`primary`, `additional`, `visiting`), designation, `valid_from`/`valid_to`. Records *where people work* |
| `unit_heads` | The current head of a unit (HoD, Dean, Registrar, Controller of Examinations, Finance Officer), dated. Holding a headship **does not by itself grant permissions**; it is the input from which role assignments are created (see [permission-architecture.md](permission-architecture.md)) |
| `role_assignments` | The actual authority: role × org-unit scope × dates, optionally delegated |

Separating *where you work*, *what office you hold* and *what you may do*
avoids the common ERP failure where moving a person between departments
silently changes their access.

### Organisational ER diagram

```mermaid
erDiagram
    INSTITUTIONS ||--o{ ORG_UNITS : contains
    ORG_UNITS ||--o{ ORG_UNITS : "parent of"
    ORG_UNITS ||--o{ ORG_UNIT_CLOSURE : "ancestor in"
    ORG_UNITS ||--o{ ORG_UNIT_EVENTS : "history"
    INSTITUTIONS ||--o{ MEMBERSHIPS : "has members"
    USERS ||--o{ MEMBERSHIPS : holds
    MEMBERSHIPS ||--o| STAFF_PROFILES : "staff details"
    MEMBERSHIPS ||--o{ UNIT_APPOINTMENTS : "works in"
    ORG_UNITS ||--o{ UNIT_APPOINTMENTS : employs
    ORG_UNITS ||--o{ UNIT_HEADS : "headed by"
    MEMBERSHIPS ||--o{ UNIT_HEADS : "serves as head"
    MEMBERSHIPS ||--o{ ROLE_ASSIGNMENTS : "is granted"
    ORG_UNITS ||--o{ ROLE_ASSIGNMENTS : "scopes"
    ORG_UNITS ||--o{ COURSES : "owns programme"

    ORG_UNITS {
        uuid id PK
        uuid institution_id FK
        uuid parent_id FK
        string kind
        string code UK
        string name
        date valid_from
        date valid_to
        string status
    }
    UNIT_APPOINTMENTS {
        uuid id PK
        uuid institution_id FK
        uuid membership_id FK
        uuid org_unit_id FK
        string appointment_type
        date valid_from
        date valid_to
    }
    UNIT_HEADS {
        uuid id PK
        uuid org_unit_id FK
        uuid membership_id FK
        string office
        date valid_from
        date valid_to
    }
```

Boundary rules: every table carries `institution_id`; every reference uses a
composite FK `(institution_id, x_id)` exactly as CP tables do today, so a
unit, appointment or programme can never point across universities. Within
the university, cross-unit references are legitimate (a CS student taking an
English elective) and are governed by permissions, not FKs.

## 2. Academic domain

### Vocabulary mapping (existing → university)

| University concept | CP implementation today | Plan |
|---|---|---|
| Academic programme (B.Tech CSE, M.A. English) | `courses` *(existing)* | Keep table; add `owning_unit_id`, `qualification_level`; call it "programme" in new APIs/UI |
| Course / paper in the catalogue (CS101) | `subjects` *(existing)*, but owned by one programme | New `catalogue_courses` owned by a department; each `subjects` row maps 1:1 to a catalogue course + curriculum item |
| Course offering in a term | implicit in `faculty_assignments` | New `course_offerings` (catalogue course × term) |
| Class section | none (one implicit section) | New `class_sections` (offering × section code) |
| Instructor allocation | `faculty_assignments` *(existing)* | New `section_instructors`; existing rows map to a default section |

The name collision (Indian usage: *programme* = degree, *course* = paper)
is resolved in the API and UI, not by renaming tables.

### Academic structure ER diagram

```mermaid
erDiagram
    ORG_UNITS ||--o{ COURSES : "owns (programme)"
    ORG_UNITS ||--o{ CATALOGUE_COURSES : "owns"
    COURSES ||--o{ REGULATIONS : "governed by"
    REGULATIONS ||--o{ CURRICULUM_VERSIONS : "defines"
    REGULATIONS }o--|| GRADING_SCALES : uses
    GRADING_SCALES ||--o{ GRADE_BANDS : contains
    CURRICULUM_VERSIONS ||--o{ CURRICULUM_ITEMS : lists
    CATALOGUE_COURSES ||--o{ CURRICULUM_ITEMS : "appears as"
    CURRICULUM_ITEMS ||--o{ ASSESSMENT_COMPONENTS : "assessed by"
    CATALOGUE_COURSES ||--o{ PREREQUISITES : requires
    ACADEMIC_YEARS ||--o{ ACADEMIC_TERMS : contains
    CATALOGUE_COURSES ||--o{ COURSE_OFFERINGS : "offered as"
    ACADEMIC_TERMS ||--o{ COURSE_OFFERINGS : "in term"
    COURSE_OFFERINGS ||--o{ CLASS_SECTIONS : "split into"
    CLASS_SECTIONS ||--o{ SECTION_INSTRUCTORS : "taught by"
    CLASS_SECTIONS ||--o{ CLASS_SESSIONS : "meets in"
    COURSES ||--o{ PROGRAMME_OUTCOMES : "PO/PSO"
    CATALOGUE_COURSES ||--o{ COURSE_OUTCOMES : "CO"
    COURSE_OUTCOMES ||--o{ CO_PO_MAPPINGS : maps
    PROGRAMME_OUTCOMES ||--o{ CO_PO_MAPPINGS : maps

    REGULATIONS {
        uuid id PK
        uuid course_id FK
        string code
        string status
        string first_cohort
        uuid grading_scale_id FK
        jsonb rules
        timestamptz frozen_at
    }
    CURRICULUM_ITEMS {
        uuid id PK
        uuid curriculum_version_id FK
        uuid catalogue_course_id FK
        int term_number
        string category
        numeric credits
        string ltp
        bool is_elective_slot
    }
    ACADEMIC_TERMS {
        uuid id PK
        uuid academic_year_id FK
        string code
        string term_type
        date starts_on
        date ends_on
    }
```

### Entities

**Academic calendar**

- `academic_years` (`2026-27`, start/end dates) and `academic_terms`
  (`term_type`: `semester`, `trimester`, `annual`, `summer`; ordinal; dates;
  registration and examination windows). Term structure is per university,
  optionally overridden per programme regulation (a programme may run
  annually while others are semester-based).

**Programmes and qualifications**

- `courses` *(existing)* gains `owning_unit_id`, `qualification_level`
  (configurable list; NSQF/NHEQF-style levels are reference data),
  `degree_type` (B.Tech, B.Sc., M.A. …) and `status`.
- `exit_qualifications` per regulation for NEP multiple entry/exit:
  e.g. certificate after N credits, diploma after M, degree, honours /
  honours-with-research — each with a credit threshold and conditions.

**Regulations (the configurable rulebook)**

A `regulation` belongs to a programme (or is shared by several via a link
table) and has a lifecycle `draft → approved → frozen → retired`.
Once **frozen**, it is immutable at the database level for the runtime role
(no UPDATE grant on frozen rows enforced by a trigger or by an immutable
`regulation_versions` table). Changes produce a new regulation version.

A regulation references or contains:

| Rule set | Representation |
|---|---|
| Credit system | credits per hour type (L/T/P), minimum/maximum credits per term, total credits for each exit qualification |
| Term structure | term type, number of terms |
| Grading scale | FK to an immutable `grading_scales` version with `grade_bands` (letter, grade point, min/max percentage, pass flag). The UGC 10-point scale is *one configured scale*, not a hard-coded rule |
| Assessment pattern defaults | internal/external weightage, minimum marks per component, attendance threshold for exam eligibility |
| Passing criteria | per component and aggregate minimums, grace rules |
| Supplementary & revaluation | allowed attempts, windows, fee hooks, whether best-of or latest counts |
| Progression | conditions to move to the next year/term (credits earned, backlogs allowed), detention rules |
| Award rules | CGPA formula, class/division bands, honours conditions |

**Typed core, JSON for the long tail.** Fields that queries filter or
compute on (credits, grade points, thresholds) are typed columns or child
tables. Rarely-queried, legally-worded options go into a validated JSONB
`rules` document whose schema is a versioned Pydantic model in code. The
JSON is never interpreted by ad-hoc code paths: one `regulation_engine`
module evaluates it, with tests per rule type.

**Curricula**

- `curriculum_versions` belong to a regulation (`version`, `status`, frozen
  like regulations). `curriculum_items` list catalogue courses per term
  with `category` (configurable list: Core, Discipline-Specific Elective,
  Generic/Open Elective, Ability Enhancement, Skill Enhancement, Value Added,
  Project/Internship, MOOC), `credits` **snapshotted** from the catalogue at
  freeze time, and elective *slots* ("choose 1 of basket X").
- `elective_baskets` / `elective_basket_items` model choice for CBCS.
- `prerequisites` (course → course, with type `pre`, `co`, `anti`/exclusion)
  are validated at registration time.

**Catalogue courses**

- `catalogue_courses`: owning department, code, title, credits, L-T-P,
  level, description, status, version. A curriculum item references a
  specific catalogue course *version*, so revising the syllabus never
  changes what a past cohort studied.

**Offerings, sections, registration**

- `course_offerings` (catalogue course × term × offering unit) and
  `class_sections` (code, capacity, mode).
- `section_instructors` (membership, role: primary/co-instructor/TA, dates).
- `course_registrations` (student programme enrolment × section, status
  `requested`, `approved`, `dropped`, `withdrawn`, with timestamps and
  approver) — the fact used by attendance, exams and fees.

### How students keep their regulation

```mermaid
flowchart LR
    A[Applicant admitted<br/>to programme P, cohort 2026] --> B[programme_enrolment<br/>regulation_id = R2024 frozen<br/>curriculum_version_id = v1]
    B --> C[term registrations<br/>validated against R2024 v1]
    C --> D[results computed with<br/>R2024 grading scale + rules]
    E[University approves R2026<br/>for cohort 2027+] -.does not affect.-> B
    F[Transfer / lateral entry /<br/>re-admission] --> G[explicit regulation change<br/>workflow + audit event]
    G --> B
```

- `programme_enrolments.regulation_id` and `curriculum_version_id` are set at
  admission (cohort rule: the regulation whose `first_cohort` matches).
- Results store the **grading scale version and rule version used**, so a
  later correction to a scale cannot silently change published grades.
- Changing a student's regulation (lateral entry, re-admission after a
  break, approved migration) is an explicit workflow with an audit event,
  never a side effect of editing the regulation.

### Student academic progression

- `term_registrations` (enrolment × term: status `registered`, `promoted`,
  `detained`, `on_leave`) record progression outcomes computed by the
  regulation engine and **approved** before they take effect.
- `academic_standing` snapshots (SGPA, CGPA, credits earned, backlogs) per
  term, computed from published results only.
- Credit transfers (`credit_transfers`: source institution, ABC reference,
  mapped catalogue course, credits, approval) cover lateral entry, MOOCs
  and Academic Bank of Credits redemption.

### Indian higher-education context (configuration, not compliance)

| Framework | Architectural implication | What the system will *not* claim |
|---|---|---|
| **NEP 2020** | Multiple entry/exit via `exit_qualifications`; 4-year UG with honours/research; credit accumulation across programmes; multidisciplinary electives via shared catalogue courses | That a programme structure is NEP-compliant |
| **UGC regulations** | Configurable credit and grading frameworks; UGC 10-point grading as seed data; minimum standards captured as regulation rules | Regulatory approval; UGC rules change and must be re-verified by the university |
| **Academic Bank of Credits / APAAR** | `student_records.apaar_id` (or ABC id), credit-transfer records with external references, export of earned credits in a documented format; integration adapter behind an interface | Live ABC/DigiLocker integration until a registered integration exists and is tested |
| **CBCS** | Course categories, elective baskets, credit-based SGPA/CGPA from configured scales, open electives across departments | That a credit allocation satisfies a specific statutory pattern |
| **OBE** | `programme_outcomes` (PO, PSO), `course_outcomes` (CO), CO–PO mapping (levels 1–3), assessment items tagged to COs, attainment computed from marks | Attainment numbers are only as good as the tagged assessments; computed, not certified |
| **NAAC / NBA** | Reporting datasets assembled from operational data (students, faculty, results, research, placements) with provenance; evidence documents via the document service | Accreditation readiness or scores |

Reference data (qualification levels, categories, grading scales) ships as
editable seed data per university.
