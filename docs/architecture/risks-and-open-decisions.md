# Risks and open decisions

Status: **open**. Items marked **blocking M1** need a decision before M1
implementation starts; others can wait for the phase named.

## 1. Assumptions

1. One university per deployment initially; the multi-institution tenant
   model stays available but is not a product goal for now.
2. The university is in India and will want NEP/UGC/CBCS/OBE/ABC/NAAC/NBA
   *support* (configuration and reporting), not certified compliance.
3. Scale: up to ~10⁵ students and a few thousand staff.
4. A small engineering team; operational simplicity beats theoretical
   scalability.
5. Existing CP data (demo or pilot) must survive migrations; no big-bang
   rewrite.
6. Development on Windows (PowerShell 5.1, Docker Desktop, Postgres on host
   port 15432 via `OPENCAMPUS_DB_PORT`); production platform not yet chosen.

## 2. Open decisions

| # | Decision | Options | Recommendation | Needed by |
|---|---|---|---|---|
| D1 | Hierarchy storage | closure table / `ltree` / recursive CTE only | Closure table (simple joins, RLS-friendly, shallow tree) | **blocking M1** |
| D2 | Module layout for new code | `app/modules/<domain>/` / keep layered folders | `app/modules/<domain>/` for new domains; CP code moves only when touched | **blocking M1** |
| D3 | Fate of `college_admin` | keep as broad admin / split into scoped roles | Seed a university-administrator assignment, replace `is_admin()` checks, then narrow | **blocking M1** |
| D4 | MFA method | TOTP / WebAuthn / email OTP | TOTP first (no provider dependency), WebAuthn later | **blocking M1** (before privileged roles go live) |
| D5 | Permission catalogue ownership | code-defined / DB-defined | Code-defined registry synced to DB (DB cannot invent permissions) | **blocking M1** |
| D6 | Workflow definitions | code / DB-configurable | Code (versioned, tested); DB stores instances | M1 |
| D7 | Regulation rule representation | fully typed tables / typed core + validated JSONB | Typed core + versioned JSONB evaluated by one engine | M3a |
| D8 | Applicant identity | full `users` account / lightweight applicant identity converted on admission | Lightweight applicant identity; convert to user + membership at enrolment | M2 |
| D9 | File storage provider | local disk / S3-compatible / university storage | Local for dev, S3-compatible (self-hosted MinIO or cloud) for production | M2 |
| D10 | Malware scanning | none / ClamAV / provider service | ClamAV sidecar; restricted types not served until scanned | M2 |
| D11 | General ledger | build double-entry GL / export to existing accounting (e.g. Tally) | Decide with the finance office; architecture supports both | M6 |
| D12 | Payment gateway | Razorpay / PayU / bank-specific / none | University's existing banking relationship decides | M6 |
| D13 | Payroll | build (PF, ESI, TDS, professional tax rules) / integrate | Integrate unless the university requires native payroll; statutory rules change yearly | M7 |
| D14 | Library | native module / integrate (Koha etc.) | Integrate if a system exists | M8 |
| D15 | Reporting performance | primary DB / materialised views / read replica | Primary + indexes; add materialised views when measured | M5–M10 |
| D16 | PostgreSQL schemas per domain | single `public` / schema per domain with per-domain roles | Single schema now; revisit for payroll/finance isolation | M6/M7 |
| D17 | Generated API client | hand-written TS types / OpenAPI-generated client | Generate once module count grows | M2 |
| D18 | Audit retention & partitioning | unbounded table / monthly partitions | Partition when > ~10⁷ rows | M5 |
| D19 | Org history depth | current tree + events / fully bitemporal tree | Current tree + events + unit snapshots on facts | M1 |
| D20 | AI data policy | allow personal data to providers / aggregate only / none | No personal or sensitive classes to external providers without an explicit institutional decision | M11 |

## 3. Technical risks

| Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|
| Term backfill from free-text `academic_period` produces mismatches | Broken links between enrolments, assignments and terms | Medium | Backfill report, manual mapping step, keep string columns until verified |
| Naming collision: `courses` = programmes, "course" = paper | Developer and user confusion | High | Vocabulary table in docs, new APIs use *programme*/*catalogue course*, UI labels changed in M3a |
| Authorisation query cost (assignments × closure per request) | Latency on every request | Medium | One indexed query per request, cached on the request context; benchmark in M1 |
| RLS `EXISTS` policies at university scale | Slow queries | Medium | Measure with seeded volume; index composite keys; keep policies simple (tenant-only where possible) |
| `college_admin` replacement misses a check | Privilege escalation or lost access | Medium | Tracked list of every `is_admin()` call, tests per endpoint before/after |
| Regulation engine complexity grows unbounded | Fragile results | High | Typed core, explicit rule types with golden tests, no free-form scripting |
| In-process background work in multi-replica deployments | Duplicate or lost jobs | Medium | `SKIP LOCKED` claims and dedupe already used; move to a dedicated worker in M12 |
| Single shared runtime DB role across all domains | A SQL injection or bug reaches any domain | Medium | Capability-gated RLS on sensitive tables; consider per-domain roles (D16) |
| HS256 single secret, no rotation | Token forgery if leaked | Low–Medium | Add `kid` rotation in M1 or M12 |
| No email verification | Account takeover via typo'd emails, fake registrations | Medium | Add verification before admissions portal opens (M2) |
| Home dashboard still on demo data | Misleading demos | High (visible) | Replace with real widgets early in M1/M4; label clearly until then |
| Frontend bundle size (~500 kB, warning already) | Slow first load on mobile | Medium | Route-level code splitting (M1 frontend work) |
| Windows-only dev scripts | Onboarding friction for non-Windows devs | Low | README already documents manual steps |

## 4. Regulatory and organisational risks

| Risk | Note |
|---|---|
| Over-claiming compliance | Never label features "NEP/UGC/NAAC compliant". Show "supports configuration for …" and keep provenance |
| DPDP Act 2023 obligations | Notice/consent, purpose limitation, retention, breach handling and children's data (some students may be minors) need the university's legal review; architecture provides classification, masking, retention classes and audit, not legal sign-off |
| ABC / APAAR / DigiLocker integration | Requires official onboarding and API access; until then only data fields and exports exist |
| Changing statutory rules (payroll tax, fee regulations) | Prefer integration or configurable rule versions; never hard-code rates |
| Institutional process variance | Each university's approval chains differ; workflow definitions must be reviewed with the registrar, CoE and finance office before M1/M5/M6 |
| Data migration from legacy systems | Unknown source systems; plan a dedicated migration track in M12 with reconciliation reports |
