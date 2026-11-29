# Communities, notifications and calendar (M7)

## M7.1 Communities and discussions

Migration `0014_communities`: `communities`, `discussion_threads` and
`discussion_replies`. All are tenant-owned: RLS is enabled and forced, and
composite FKs keep the target course/subject and every author or remover
inside the institution. The runtime role has **no DELETE**: threads and
replies are soft-removed (`removed_at`, `removed_by_membership_id`), so
discussion history is kept; the API returns them with `removed: true` and
no title or body.

| Kind | Members who see it | Moderators |
| ---- | ------------------ | ---------- |
| `institution` | every active member | college admins |
| `course` | students actively enrolled in the course, faculty teaching in it | college admins |
| `subject` | students enrolled in the subject's course, faculty teaching the subject | admins and faculty teaching the subject |

- **Creating communities:** admins create any kind; faculty create
  communities only for subjects they teach; students do not create them.
  Faculty get no institution-wide or course-level powers.
- **Posting:** anyone who can see an *active* community. Replies also need
  an open thread (not locked, archived or removed).
- **Authors** always come from the session. Unknown fields (author, pinned,
  institution) are rejected (422). Only authors edit their own words
  (`edited_at` is recorded). Moderators pin, lock, archive and remove; they
  never rewrite.
- **Community status:** `active`; `locked` (readable, no new threads or
  replies); `archived` (read-only, hidden unless `include_archived=true`;
  even moderation actions are refused until restored). Archived threads are
  hidden from non-moderators.
- **Rate limit:** threads and replies share `OPENCAMPUS_RATE_LIMIT_COMMUNITY_POST`
  (default `10/60,200/86400` per member).

| Method | Path |
| ------ | ---- |
| GET / POST | `/api/community/communities` (`?include_archived=`) |
| GET / PATCH | `/api/community/communities/{id}` |
| POST | `/api/community/communities/{id}/lock` · `/unlock` · `/archive` · `/restore` |
| GET / POST | `/api/community/communities/{id}/threads` |
| GET / PATCH | `/api/community/threads/{id}` |
| POST | `/api/community/threads/{id}/moderate` `{action: pin\|unpin\|lock\|unlock\|archive\|unarchive}` |
| POST | `/api/community/threads/{id}/remove` |
| POST | `/api/community/threads/{id}/replies` |
| PATCH | `/api/community/replies/{id}` |
| POST | `/api/community/replies/{id}/remove` |

## M7.2 — In-app notifications

### Model
| Table | Purpose | RLS |
|---|---|---|
| `notification_events` | Transactional outbox: one row per domain event (kind, ref id, actor, small payload, attempts, last error class). | tenant-only; SELECT/INSERT/UPDATE |
| `notifications` | One row per recipient: kind, title (≤200), message (≤500), `ref_kind`/`ref_id`, `dedupe_key`, `read_at`, `expires_at`. Unique `(institution_id, user_id, dedupe_key)`. | INSERT: tenant; SELECT/UPDATE: tenant **and** `user_id = app_current_user()`. No DELETE grant. |
| `notification_preferences` | One row per (institution, user); missing row = everything on. | SELECT: tenant; INSERT/UPDATE: owner only |

### Delivery
1. A service that changes state calls `emit()` in the **same transaction**. If the change rolls back, the event never existed.
2. After commit, an SQLAlchemy `after_commit` hook hands the event id to a small thread pool (`OPENCAMPUS_NOTIFICATIONS_DISPATCH=background`, default). The request never waits on fan-out. Tests use `inline`.
3. `process_event` claims the event with `FOR UPDATE SKIP LOCKED`, builds recipients from current data (enrolment, teaching, community visibility), drops opted-out users, and inserts with `ON CONFLICT DO NOTHING` on the dedupe key. Each row is written in its recipient's user context, because ON CONFLICT must see the conflicting row and rows are readable only by their owner.
4. Failures never reach the request. They are logged as `event id + exception class` only (no titles, bodies or names), counted on the event, and retried by the sweeper; after 5 attempts the event is closed with its error kept.
5. The sweeper (daemon thread, every `OPENCAMPUS_NOTIFICATIONS_SWEEP_SECONDS`, default 60, `0` disables) retries pending events and sends **deadline reminders** 24 h before an assignment is due to enrolled students who have not submitted. `python -m app.cli notifications-sweep` runs one pass (for cron, or multi-process deployments that disable the thread).

No distributed queue: one Postgres table plus `SKIP LOCKED` is enough at college scale, and several API processes can sweep concurrently without double-sending.

### Events
| Kind | Trigger | Recipients | Category |
|---|---|---|---|
| `announcement_published` | draft → published | announcement audience (same rules as the feed), minus author | announcements |
| `assignment_published` | first publication | students actively enrolled in the course | assignments |
| `submission_received` | student submits | faculty teaching the subject | assignments |
| `submission_graded` | grade recorded | the student | assignments |
| `assignment_due_soon` | sweeper, ≤24 h before due | enrolled students without a submission | assignment_reminders |
| `session_changed` / `session_cancelled` | time/room/teacher change or cancellation of a future session | enrolled students for that period + the teacher | timetable |
| `community_thread` | faculty/admin starts a thread | everyone who can see the community | community |
| `community_reply` | reply | thread participants who can still see it, minus author | community |
| `membership_changed` | admin changes role or reactivates | the member | essential (cannot be disabled) |

Student-started threads do not broadcast (avoids one post pinging a whole cohort).

### API (`/api/notifications`, session-scoped)
| Method | Path | Notes |
|---|---|---|
| GET | `` | `unread_only`, `limit`, `offset`; newest first; expired hidden |
| GET | `/unread-count` | |
| POST | `/{id}/read` | idempotent; another user's id → 404 |
| POST | `/read-all` | |
| GET / PUT | `/preferences` | five optional switches; unknown fields (e.g. `account`) → 422 |

### Frontend
Top-bar bell: a dot (not a counter) when unread exist; polls the count every 60 s while the tab is visible and on focus; the panel lists the 8 newest, marks read on open and navigates to the record. `/notifications` holds the full inbox (unread filter, paging, mark all read) and preference switches.

### Limitations
- In-app only: no email or push delivery.
- Polling, not live push (60 s worst-case latency for the dot).
- Background dispatch runs in the API process; a crash between commit and dispatch is recovered by the next sweep (≤60 s), not instantly.
- Reminder window is fixed at 24 h.

## M7.3 — Academic calendar and integrations

### What the calendar contains
Derived on read from existing records; nothing is copied, so it cannot drift.

| Kind | Source | Who sees it |
|---|---|---|
| `class` | timetable sessions (cancelled ones kept, marked) | students: sessions of courses they're actively enrolled in for that year/period; faculty: sessions they teach; admins: whole institution |
| `deadline` | `due_at` of **published** assignments | students: enrolled course, once `available_from` has passed; faculty: subjects they teach; admins: all |
| `announcement` | **important/urgent** published announcements, as all-day items on their local publication date | same audience rules as the announcements feed |

Each source record produces exactly one event with UID `{kind}-{id}@opencampus`; the service keys events by UID, so nothing is duplicated across sources, refreshes or exports.

### Timezones
Ranges are given as dates and interpreted as local midnight-to-midnight in the institution's timezone (built from wall-clock dates, so DST weeks are 167/169 h, not shifted). API times are UTC (`Z`); every response names the institution `timezone`, and the UI renders times in it.

### API (`/api/calendar`)
| Method | Path | Notes |
|---|---|---|
| GET | `/events` | `start`, `end` (dates, end exclusive, ≤366 days), `kinds` (comma list), `subject_id`, `course_id`, `scope=personal\|institution` (institution: admins only, 403 otherwise) |
| GET | `/export.ics` | same filters; authenticated; `Cache-Control: no-store`; rate-limited (`calendar_export`) |
| GET | `/feed` | subscription status (hint = last 4 chars, last fetched) |
| POST | `/feed` | create/rotate token; returned **once**; rate-limited (`calendar_token`) |
| DELETE | `/feed` | revoke |
| GET | `/feed/{token}.ics` | public read-only feed, −30 to +180 days; rate-limited per token (`calendar_feed`) |

### ICS output (RFC 5545, hand-written, validated in tests with the `icalendar` parser)
UTC `DTSTART/DTEND`; all-day notices as `VALUE=DATE`; `X-WR-TIMEZONE`, `X-WR-CALNAME`, `REFRESH-INTERVAL:PT1H`; stable UID; `SEQUENCE` = seconds since 2020 of the record's last update (fits 32-bit clients; two edits in the same second share a value, `LAST-MODIFIED` still differs); `STATUS:CANCELLED` for cancelled classes; 75-octet folding and TEXT escaping.

### Subscription tokens — security and privacy
- Token: `ocf_` + 256 random bits (`secrets.token_urlsafe(32)`). Never derived from a user or membership id.
- Stored as SHA-256 only (`calendar_feeds.token_hash`); the plaintext exists only in the one creation response.
- One active token per member per institution (partial unique index). Rotation revokes the previous token; revocation is a timestamp (no DELETE grant, history kept).
- RLS: members read/update only their own rows. The public endpoint sets a transaction-local `app.feed_token_hash`; a row is visible only if its hash matches, so the secret is required to find it.
- The feed runs with the owner's **current** permissions: withdrawal, suspension or role changes apply on the next fetch. Unknown, revoked or suspended → identical 404.
- **Privacy implication:** anyone holding the URL can read that member's schedule (class times, rooms, teachers, deadline titles) without signing in, and calendar apps may keep copies and fetch from their own servers. The UI says this and recommends rotating if the link is shared. Responses send `Referrer-Policy: no-referrer` and `X-Robots-Tag: noindex`.

### Integrations actually supported
- `.ics` download (any calendar app that imports iCalendar).
- Read-only subscription URL (Google Calendar "From URL", Apple Calendar, Outlook "Subscribe from web" can consume it; refresh timing is controlled by those apps, often hours).
- **Not implemented:** two-way Google Calendar / Microsoft Outlook sync, OAuth, push. `app/calendar/sync.py` defines a `CalendarSyncProvider` protocol with an empty registry as the extension point only.

### Frontend
`/calendar`: month grid, week columns and agenda (phones get agenda/week only), type indicators distinguished by colour and shape (circle/diamond/square), course/subject/type filters, an event details panel linking to the source page, `.ics` export of the visible range, and subscription link management.

### Limitations
- Notices only for important/urgent announcements (normal ones would flood the grid).
- Week view lists events per day, not an hourly grid.
- Feed window fixed at −30/+180 days; no per-feed filters persisted.
