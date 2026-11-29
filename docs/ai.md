# AI layer (M6)

OpenCampus's AI features sit on top of the existing academic services and
permissions. Nothing is AI-only: search and the study plan work with no model
configured, and the assistant refuses to answer (rather than inventing a
reply) when no provider is set up.

## Architecture

```
/api/ai/* routes ──▶ app/ai/assistant.py (orchestration)
                        ├─ conversations.py   persistence (tenant + owner)
                        ├─ retrieval.py       permitted academic context (M6.2)
                        ├─ prompts.py         instructions, untrusted-data framing
                        ├─ providers/         LLMProvider interface + Anthropic
                        └─ rate limiter       existing fixed-window limiter (ai_user)
```

Route handlers never call a model; only `providers/` does.

### Provider configuration

| Variable | Default | Meaning |
| -------- | ------- | ------- |
| `OPENCAMPUS_AI_PROVIDER` | `none` | `none` keeps AI off (503 `ai_unavailable`); `anthropic` enables Claude |
| `ANTHROPIC_API_KEY` | — | read by the Anthropic SDK itself; never stored, logged or returned by OpenCampus |
| `OPENCAMPUS_AI_MODEL` | `claude-opus-5-5` | model id |
| `OPENCAMPUS_AI_EFFORT` | `medium` | `low`/`medium`/`high`/`xhigh`/`max` (answer depth vs cost) |
| `OPENCAMPUS_AI_MAX_OUTPUT_TOKENS` | `16000` | per answer |
| `OPENCAMPUS_AI_TIMEOUT_SECONDS` | `120` | per request (SDK retries transient errors twice) |
| `OPENCAMPUS_AI_REFUSAL_FALLBACKS` | `true` | Claude API server-side fallback when a request is declined by a safety classifier |
| `OPENCAMPUS_RATE_LIMIT_AI_USER` | `10/60,150/86400` | assistant messages per user per minute / day |

The Anthropic integration uses the official `anthropic` Python SDK (pinned
in `requirements.txt`). It caches the stable system prompt and keeps
per-request context in the user turn. A provider must implement
`LLMProvider.generate(GenerationRequest) -> GenerationResult` and raise
`ProviderError` / `ProviderRefusal`; adding one means a new module in
`providers/` and a branch in `get_provider()`.

### Failure behaviour

The question and the answer are stored **together, only after** the model
answered. Refusals (`422 ai_refused`), provider errors (`502`), unreachable
or busy provider (`503`) and rate limits (`429`) store nothing; the web app
keeps the typed question for a retry. Provider error details stay in the
server log; clients get a stable code and a plain message.

## M6.1 Academic assistant

Tables (`0012_ai_assistant`):

- `ai_conversations` — `institution_id`, `user_id`, `title`, timestamps.
- `ai_messages` — `conversation_id`, `user_id`, `position` (unique per
  conversation: deterministic order), `role`, `content`, `model`,
  `input_tokens`, `output_tokens` (usage tracking), `created_at`.

RLS is enabled and forced with policies requiring **both**
`institution_id = app_current_tenant()` and `user_id = app_current_user()`.
A composite FK pins each message to its conversation's institution and owner.
Messages have no UPDATE grant. Users may delete their own conversations
(messages cascade).

| Method | Path | Notes |
| ------ | ---- | ----- |
| GET | `/api/ai/status` | `{available}` only |
| GET / POST | `/api/ai/conversations` | caller's conversations / start one |
| GET / DELETE | `/api/ai/conversations/{id}` | history (ordered) / delete own |
| POST | `/api/ai/conversations/{id}/messages` | `{content ≤ 4000, style: default\|simpler\|examples\|step_by_step}` |

Any active member may use the assistant; what it knows depends on their
role. The model receives the member's first name, role, institution and the
subjects their enrolments (students) or teaching assignments (faculty)
grant — never email addresses or other people's data. For graded work the
instructions ask the assistant to teach and give hints, not to write the
answer to submit.

## M6.2 Contextual academic search

### Retrieval

`app/ai/retrieval.py` builds context in four steps:

1. **Scope.** The caller's role and grants (active enrolment, active
   teaching assignment, admin).
2. **Sources.** Every source reuses the visibility condition of its academic
   API, so retrieval sees exactly what the member could open:
   - published learning resources (`resources._visible`);
   - published, available assignments (`coursework._visible`);
   - announcements addressed to the caller (`announcements._audience_condition`, unexpired);
   - active subjects in scope;
   - upcoming classes (`timetable._personal_condition`, next 8 days).
   Drafts, archived items, submissions, grades and other people's records
   are never candidates.
3. **Ranking.** PostgreSQL full-text search (english configuration, OR of
   the question's topic words, `ts_rank_cd`), plus *digests* for intents
   detected from the wording ("upcoming assignments", "announce",
   "classes this week", "notes for CS101"), filtered to subjects the
   question names. GIN expression indexes (`*_fts`, migration 0013) match
   the document expressions.
4. **References.** Up to 8 records, each tagged `S1…S8` with kind, id,
   title and subject.

Why not embeddings: pgvector is not part of the supported PostgreSQL image,
an embedding provider would be a second paid dependency, and full-text
search with intent digests answers the target questions at college scale.
`retrieve()` is the single seam to swap in vector search later.

### Grounding

Records go into the user turn as escaped `<record tag="S1" …>` blocks
inside `<opencampus_records>`; with nothing found, the model is told so
explicitly. The system prompt requires citing `[S#]` for record-based
facts, no citation for general knowledge, and saying when something could
not be found. After the answer, the server **removes every `[S#]` that was
not supplied**, marks which supplied records were cited, and stores the
references in `ai_messages.sources` (JSONB, references only). The UI lists
cited records under "From your OpenCampus records" (linked), and the rest
under "Also consulted".

### Prompt injection

Retrieved text is untrusted: it is escaped (`<` `>` become entities, so a
record cannot close its tag), placed in the user turn rather than the
system prompt, and the system prompt tells the model to treat it as data.
More importantly, safety does not depend on the model obeying: retrieval
has already restricted the data to what the member may see, and the model
has no tools, so instructions inside a record cannot fetch drafts, other
students' submissions or another institution's content. Tests plant an
injection in a published note alongside a draft and another student's
submission, and assert that neither appears in what is sent to the model.

| Method | Path | Notes |
| ------ | ---- | ----- |
| GET | `/api/ai/search?q=&limit=` | `q` 2–300 chars, `limit` ≤ 20; no model involved, works with AI off |

## M6.3 Personalised learning intelligence

No new tables: the overview is computed on request from the student's own,
current records (`app/ai/learning.py`), so it is always up to date and holds
no derived profile.

**Overview** (students only; faculty/admins get `403 students_only`):

- **Tasks:** each published, available assignment in the student's active
  enrolments, with its state: `upcoming`, `overdue_open` (late window still
  accepts), `overdue_closed`, `submitted` or `graded`, plus marks if graded.
- **Classes** in the next 7 days, and published resources.
- **Per subject:** resources (and how many are new in the last 7 days),
  assignments, how many submitted and graded, and the next class.
  "Progress" means submissions counted; nothing else.

**Recommendations** come from transparent rules. Each one carries its rule
id, a plain explanation of its basis, the subject, links to the records
behind it, a priority, `created_at` and `relevant_until`:

| Rule | Fires when | Priority |
| ---- | ---------- | -------- |
| `deadline_soon` | not submitted, window open, due within 3 days | high |
| `late_window_open` | deadline passed, late submissions still accepted, not submitted | high |
| `review_before_deadline` | with `deadline_soon`: the subject's latest published resources | medium |
| `prepare_class` | a class in the next 48 hours (+ that subject's latest resources) | medium |
| `new_material` | resources published in a subject in the last 7 days | medium |
| `read_feedback` | graded with written feedback in the last 7 days | low |

At most 6 are shown, ordered by priority, then by how soon they stop being
relevant. IDs are stable for the same rule and records. There is no
ability estimation, grade prediction, weak-topic inference, attendance,
profiling or comparison between students; a test asserts that the response
carries no such fields.

**Optional model step:** `POST /api/ai/learning/plan` asks the model to turn
the current recommendations into a short plan. It is given only those
recommendation lines (escaped): no submissions, feedback text or
instructions. It is rate-limited like the assistant, returns `503` without
a provider, and is labelled in the UI as written from the recommendations
only.

| Method | Path | Notes |
| ------ | ---- | ----- |
| GET | `/api/ai/learning/overview` | students; no model involved |
| POST | `/api/ai/learning/plan` | students; needs a provider |

## Limitations

- **The live provider was not exercised in this environment** (no API key;
  no billed calls). The Anthropic adapter is tested against a stub of the
  SDK client: request shape, text extraction, refusal and error mapping.
  Assistant behaviour is tested with a scripted test provider that exists
  only in `tests/`.
- Answers are not streamed: the UI waits for the whole answer (typically
  seconds; up to the configured timeout).
- Retrieval is keyword-based: synonyms the text does not contain are not
  matched; there are no embeddings.
- At the data sizes tested, the planner did not use the full-text GIN
  indexes (the tenant index was cheaper), so index use at scale is untested.
- Conversation history sent to the model is the last 20 messages; older
  context is not summarised.
- Usage is tracked per message (tokens, model); there is no admin usage
  dashboard or per-institution budget yet.
- No file uploads, so documents cannot be attached to questions.
