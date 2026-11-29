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
