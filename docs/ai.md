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
