# Shared institutional services

Status: **proposed**, except where marked *(existing)*. Each service is
introduced when the first real workflow needs it (see the roadmap), in its
smallest useful form. Shared services live in `app/platform/` (proposed
package) and are called by domain modules; they never import domain code.

```mermaid
flowchart TB
    subgraph Domains
        ADM[Admissions/SIS]
        ACA[Academic]
        EXM[Examinations]
        FIN[Finance]
        HR[HR]
    end
    subgraph Platform services
        AUD[Audit]
        WF[Workflow / approvals]
        DOC[Documents]
        NTF[Notifications - existing outbox]
        RPT[Reporting & exports]
        JOB[Durable jobs]
    end
    Domains --> AUD
    Domains --> WF
    Domains --> DOC
    Domains --> NTF
    Domains --> RPT
    WF --> NTF
    WF --> AUD
    DOC --> AUD
    RPT --> JOB
    NTF --> JOB
```

## 1. Audit

**Purpose:** answer "who did what, to which record, when, under which
authority" for every administrative or academic change.

`audit_events` (append-only: runtime role has `SELECT, INSERT` only, like
`submissions` today):

| Column | Notes |
|---|---|
| `id`, `institution_id`, `occurred_at` | |
| `actor_user_id`, `actor_membership_id` | NULL for system jobs (`actor_kind = system`) |
| `via_assignment_id` | the role assignment (possibly delegated) that authorised the action |
| `action` | stable code, e.g. `exam.result_batch.published` |
| `entity_type`, `entity_id` | affected record |
| `org_unit_id` | scope of the record (for scoped audit queries) |
| `changes` | JSONB `{field: [before, after]}` for whitelisted, non-sensitive fields |
| `sensitive_fields_changed` | list of field *names* only for sensitive fields (no values) |
| `request_id`, `ip_hash`, `user_agent_hash` | correlation without storing raw identifiers |
| `reason` | mandatory for critical actions (e.g. mark correction after publication) |

Rules:

- Written by the service **in the same transaction** as the change
  (`audit.record(db, grant, action, entity, changes=...)`). If the change
  rolls back, the audit row does too; if the audit insert fails, the change
  fails.
- Field-level redaction is declared per entity (`AUDITED_FIELDS`,
  `SENSITIVE_FIELDS`): passwords, tokens, bank details, Aadhaar-like
  identifiers, marks before publication and salary amounts are never copied
  into `changes`.
- Reading audit logs is itself a permission (`audit.read`), scoped by
  `org_unit_id`.
- Retention: kept for the life of the institution by default; partitioning
  by month is planned when volume requires (open decision).
- `membership_events` *(existing)* stays; new membership changes also emit
  audit events.

## 2. Workflow / approvals

**Purpose:** multi-stage approvals with assignment, delegation,
rejection/resubmission and history — for curriculum approval, result
publication, refunds, leave, certificate issue, regulation changes.

**Smallest design:** workflow *definitions* are Python code (versioned with
the application, reviewed, tested); the database stores *instances*.

```python
# illustrative only
RESULT_PUBLICATION = WorkflowDefinition(
    key="exam.result_publication", version=1,
    stages=[
        Stage("moderation_review", approver=HasPermission("exam.results.moderate", scope="subject_unit")),
        Stage("coe_approval", approver=HasPermission("exam.results.publish", scope="university"),
              forbid_actors=["submitted_by", "previous_approvers"]),
    ],
    on_approved="exams.services.results.publish_batch",
)
```

Tables:

| Table | Purpose |
|---|---|
| `approval_requests` | instance: definition key + version, subject (`entity_type`, `entity_id`), `org_unit_id`, status (`draft`, `pending`, `approved`, `rejected`, `withdrawn`, `returned`), submitted_by, current stage |
| `approval_steps` | one per stage reached: stage key, resolved approver rule, assigned membership (optional), due date, status |
| `approval_actions` | append-only history: approve / reject / return-for-changes / comment / reassign / delegate, actor, via_assignment, comment, timestamp |

Behaviour:

- Approvers are **resolved from permissions and scope at the time the step
  opens** (and re-checked when they act), not from hard-coded people, so
  role changes and delegations apply automatically.
- Rejection ends the request; *return* sends it back to the submitter, who
  resubmits a new revision (revision number increments; history kept).
- The engine guarantees separation of duties (`forbid_actors`).
- Domain side effects run through a registered handler **inside the same
  transaction** as the final approval; the handler re-validates the domain
  state (e.g. marks unchanged since submission, using a version stamp).
- Notifications use the existing outbox (`approval_step_opened`,
  `approval_decided`).
- No BPMN engine, no visual designer, no timers beyond due-date reminders
  run by the sweeper.

## 3. Documents

**Purpose:** admission documents, certificates, syllabi, evidence for
accreditation, HR files, learning resources with files.

Pre-requisite: a storage provider. `app/services/storage.py` *(existing)*
defines a `FileStorage` protocol and currently returns **no provider**.

| Table | Purpose |
|---|---|
| `documents` | id, institution, owner (membership or org unit), `document_type` (configurable), `classification` (`public`, `internal`, `confidential`, `restricted`), linked entity (`entity_type`, `entity_id`), retention class, status |
| `document_versions` | append-only: version number, `storage_key`, filename, media type, size, SHA-256, uploaded_by, uploaded_at, virus-scan status |
| `document_access_grants` | optional explicit grants beyond the defaults (share with a reviewer, a committee) with expiry |

Rules:

- Access is decided by the **owning domain's rules** plus classification:
  an admission document is readable by the applicant and by admissions staff
  with scope over the programme; a payslip only by the employee and payroll.
  The document service asks the domain via a registered policy function; it
  does not have its own role system.
- Downloads go through an authorised endpoint that streams from the
  provider; storage keys are opaque and scoped by institution (rule already
  written in `storage.py`). No public bucket URLs.
- Providers: local filesystem (development), S3-compatible object storage
  (production) — decision in [risks-and-open-decisions.md](risks-and-open-decisions.md).
- Retention classes define minimum retention and disposal eligibility;
  disposal is a workflow, never automatic deletion, and leaves a tombstone.
- Uploads validated for type and size; malware scanning is a provider hook
  (status stays `unscanned` until a scanner is configured, and restricted
  types are not served while unscanned).

## 4. Notifications *(existing, extended)*

Already implemented (CP-M7.2): transactional outbox (`notification_events`),
per-recipient `notifications` with dedupe keys, preferences, sweeper
retries, logs without content. Extensions:

- New event kinds per domain (approval steps, fee due, result published,
  leave decided) registered alongside builders in `notifications/dispatch.py`.
- `notification_deliveries` (notification × channel: `in_app`, `email`,
  `sms`, `push`; status `pending`, `sent`, `failed`, `suppressed`; provider
  message id; attempts). In-app remains the only implemented channel until a
  provider is configured; email reuses the existing SMTP sender.
- Channel adapters behind a `DeliveryChannel` protocol; SMS/push providers
  are **not** chosen or integrated in this architecture.
- Mandatory notifications (account, result publication, fee deadlines) are
  marked essential and cannot be disabled, as today.
- Recipient resolution for staff events uses permissions and scope (e.g.
  "everyone who can approve refunds in Finance").

## 5. Reporting

**Purpose:** department, faculty and university reports and exports,
permission-aware.

- **Read services per domain**, not a generic query builder:
  `academic.reports.enrolment_by_programme(grant, term)` etc. Each takes the
  caller's `Grant` and filters by scope units, so a dean automatically gets
  their faculty and a HoD their department.
- Aggregation levels: department → faculty/school → university, via the
  closure table. Small-cell suppression (e.g. counts < 5 shown as "<5") for
  reports that could re-identify students, configurable per report.
- **Exports**: CSV/XLSX generated by a durable job (`export_jobs`: report
  key, parameters, requested_by, scope snapshot, status, document id of the
  result, expiry). The result file is a `document` with classification
  inherited from the report. Exports are audited.
- Performance: start with SQL views and indexed queries on the primary
  database; introduce materialised views or a read replica only when
  measured (open decision).
- Accreditation datasets (NAAC/NBA) are reports with provenance (which
  records, which term), not hand-entered numbers.

## 6. Durable jobs

Needed by exports, bulk imports (admissions, marks), result processing and
notification retries. Generalise the outbox pattern:

- `jobs` table: kind, payload (ids only), institution, status, attempts,
  `run_after`, `locked_by`, `locked_at`, last_error (class only).
- Workers claim with `FOR UPDATE SKIP LOCKED`; run in the API process
  (thread, as the notification sweeper does today) or as a separate
  `python -m app.cli worker` process using the same code.
- No message broker. Revisit only if job volume or latency demonstrably
  exceeds what Postgres polling handles.
