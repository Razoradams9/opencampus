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
