# Institution administration (M5)

The administration area (`/admin` in the web app, `/api/admin` in the API)
is for **college admins** of the session's active institution. Every route
uses the existing `require_roles(college_admin)` dependency: the role is read
from the membership row on each request, the institution from the server-side
session. Students, faculty and platform admins without a membership get 403.
It is part of the single web app for now and uses the same client-independent
API a separate administration app will use later.

## M5.1 Institution dashboard and settings

`0010_institution_profile` adds to `institutions`: `description`,
`contact_email`, `contact_phone`, `website_url` (http/https, DB check),
`address`, `current_academic_year` (`YYYY-YY`, DB check) and
`current_academic_period`.

| Method | Path | Notes |
| ------ | ---- | ----- |
| GET | `/api/admin/institution` | settings of the active institution |
| PATCH | `/api/admin/institution` | name, description, contact, website, address, current year/period |
| GET | `/api/admin/overview` | live figures (below) |

College admins **cannot** change slug, status, open registration or timezone
(platform-managed; sending them is a 422). There is no logo field: OpenCampus
has no file storage yet.

The overview is computed on each request from the active institution's rows
(no caching, no sample values):

- **People:** active students, faculty and admins; suspended memberships.
- **Academics:** active courses; active subjects of active courses; active
  enrolments; active teaching assignments; scheduled classes this week (in the
  institution's timezone).
- **Coursework:** published assignments due in the next 14 days; *pending
  submissions* = each student's latest attempt with no grade yet; submissions
  in the last 7 days.
- **Lists:** the next 6 deadlines, with submitted vs actively enrolled
  students; the 5 most recent published announcements.

## M5.2 Users and memberships

`0011_membership_administration` adds two tenant-owned tables (RLS enabled
and forced, tenant policies, no DELETE):

- **`membership_events`** — append-only (runtime role: `SELECT, INSERT`)
  history: `joined` (via registration, invitation, platform or CLI),
  `role_changed`, `suspended`, `reactivated`, with the acting user. Recorded
  by every path that creates or changes a membership, including the existing
  `PATCH /api/institution/members/{id}`. Earlier changes were not recorded.
- **`invitations`** — `email`, `role` (DB check: `student` or `faculty`
  only), `token_hash` (SHA-256, unique), `created_by_membership_id`,
  `expires_at` (7 days), `accepted_at` + `accepted_membership_id`,
  `revoked_at`. One pending invitation per email per institution
  (partial unique index).

### Endpoints

| Method | Path | Access |
| ------ | ---- | ------ |
| GET | `/api/admin/members?q=&role=&status=&limit=&offset=` | college admin |
| GET | `/api/admin/members/{id}` | detail: enrolments, teaching, history |
| PATCH | `/api/admin/members/{id}` `{role: student\|faculty, status}` | college admin |
| GET | `/api/admin/invitations?status=pending\|accepted\|revoked\|expired` | college admin |
| POST | `/api/admin/invitations` `{email, role}` | returns `accept_url` once + `delivery` |
| POST | `/api/admin/invitations/{id}/revoke` | pending/expired only |
| POST | `/api/invitations/lookup` `{token}` | public: institution, role, email, status |
| POST | `/api/invitations/accept` `{token}` | signed in, email must match |
| POST | `/api/invitations/register` `{token, full_name, password}` | public, rate-limited like registration |
| PATCH | `/api/platform/institutions/{slug}/members/{id}` `{role, status}` | platform admin; may grant/remove college_admin |

### Rules

- Admins move members between student and faculty and suspend/reactivate
  them. They cannot change themselves or another college admin, and cannot
  grant `college_admin` (platform-only, unchanged from M2). No API sets
  `is_platform_admin` (CLI only); unknown fields are rejected (422).
- **Last admin:** the platform endpoint refuses to demote or suspend the
  last active college admin (`409 last_admin`), under row locks so two
  concurrent demotions cannot both pass. College admins cannot reach that
  state at all (they cannot modify admins or themselves).
- Suspension and role changes apply on the member's **next request**:
  `get_tenant` re-reads the membership on every call.
- No user is ever deleted; memberships are suspended, not removed.
- **Adding existing users** goes through an invitation they accept while
  signed in. Admins cannot attach accounts directly: that would add people
  without consent and reveal which emails are registered.

### Invitation security

- Token: 256 bits from the OS CSPRNG; only the SHA-256 hash is stored and
  it is never returned. The link carries the token in the URL **fragment**
  (`/invite#token=…`), so it does not reach server logs; API calls send it
  in the body.
- Single use: acceptance locks the row and sets `accepted_at` in the same
  transaction that creates the membership. Expired, used and revoked
  invitations answer `410`.
- Accepting requires the signed-in account's email to equal the invited
  email (`403 invitation_email_mismatch`). Registering through an invitation
  uses the invited email (it is not an input); if an account already exists
  the invitee must sign in.
- The membership is always created in the invitation's own institution.
  Token lookups run outside any tenant through one extra RLS policy that
  matches `token_hash` against a transaction-local setting
  (`app.invitation_token`), so a lookup can see exactly one row.
- A suspended member is not reactivated by accepting an invitation.

### Email delivery

Invitations are sent through the existing email service. With
`OPENCAMPUS_EMAIL_MODE=dev_file` (the development default) the message is
**saved to a local folder, not delivered**; the API reports
`delivery: "dev_file"` and the admin UI says plainly that nothing was sent
and shows the link to share. With `smtp`, the message is handed to the
configured mail server (`delivery: "smtp"`); delivery is best-effort and
failures are logged.

## M5.3 Academic administration

No new tables: the screens use the existing academic API (`docs/academic.md`),
which already enforces every rule (college admin role, tenant scoping,
composite FKs, semester/credit checks, enrolment transitions, faculty
eligibility, GiST overlap constraints). One backend addition: enrolments can
be filtered by `academic_period` (whitespace-normalised).

| Section | What admins do | API used |
| ------- | -------------- | -------- |
| Courses & Subjects (`/admin/courses`) | create/edit/archive/restore courses; add/edit/archive subjects; course structure as a semester spine with credit totals | `/api/academic/courses…`, `/subjects…` |
| Enrolments (`/admin/enrolments`) | filter by course, year, period, status; enrol active students; change status (allowed transitions only; final states confirmed); one student's history (`?student=`) | `/api/academic/enrolments…`, `/api/admin/members?role=student` |
| Faculty Assignments (`/admin/faculty`) | assign active faculty to subjects (course derived from subject); end assignments; responsibilities grouped by teacher with credit load | `/api/academic/faculty-assignments…` |
| Timetable (`/admin/timetable`) | weekly institution view filtered by course, faculty, room and week; schedule, edit, cancel sessions; rooms | `/api/academic/timetable…`, `/rooms` |

Session times are entered in the institution's timezone and converted to
UTC in the browser (`zonedToUtc`, DST-safe). When the server rejects a
booking (`room_conflict` / `faculty_conflict`), the view jumps to that week
and highlights the clashing sessions; the form keeps its values.

## Limitations

- No logo/branding upload (no file storage provider).
- Invitation emails are only delivered when SMTP is configured.
- Membership history starts with M5.2; earlier changes were not recorded.
- College admins cannot appoint or remove other college admins (platform
  operators do, via the API; there is no platform UI yet).
- Course/subject codes cannot be reused after archiving (unique per
  institution / course, archived rows included).
