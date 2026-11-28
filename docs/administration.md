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
