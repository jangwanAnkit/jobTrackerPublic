# AI-Native Layer for Job Tracker CRM — Design

**Date:** 2026-04-07  
**Status:** Approved

## Overview

Add an AI layer to Job Tracker CRM that wraps around existing slash commands, providing:
- Natural language job tracking via Telegram
- AI-powered email parsing with intent detection
- Multi-provider LLM support (OpenAI, Cerebras, NVIDIA, OpenRouter, Gemini)

The key invariant: **all write operations still go through `services.py`**. The AI layer only affects _how the input arrives_ at that function.

---

## Architecture

```
Telegram Message / Email
          │
          ▼
    ┌─────────────────┐
    │ Intent Router   │  ← Existing slash command check (unchanged)
    └─────────────────┘
          │
    ┌─────┴────────────────────────────┐
    ▼                                  ▼
Slash Command                  Plain Text/URL
(bypass AI)                    ┌──────────────────┐
                                │  LLM Parser      │ ← instructor + multi-provider
                                │  (telegram_ai)   │
                                └──────────────────┘
                                      │
                        ┌─────────────┼─────────────┐
                        ▼             ▼             ▼
                   Job Write      Job Read      URL Scrape
                   (services.py)  (ORM)        (trafilatura)
```

---

## Components

### 1. LLM Client Module (`jobs/llm_client.py`)

- Multi-provider factory function `get_instructor_client(provider, api_key)`
- Provider configs: OpenAI, Cerebras, NVIDIA, OpenRouter, Gemini
- Uses `instructor.from_openai()` pattern from resume-builder
- Returns instructor-patched client for tool calling

### 2. Pydantic Schemas (`jobs/ai_schemas.py`)

| Schema | Purpose |
|--------|---------|
| `JobUpsertPayload` | Maps to `services.py` upsert logic |
| `JobStatus` | Enum: applied, interview, offer, rejected, wishlist |
| `TelegramIntent` | Enum: add_job, update_job, query, unknown |
| `TelegramParseResult` | Intent + extracted job data or query text |
| `EmailParseResult` | Intent + company/title/status/notes from emails |

### 3. Telegram AI Layer

| File | Purpose |
|------|---------|
| `jobs/telegram_ai.py` | URL scraping + freeform message AI parsing |
| `jobs/telegram_query.py` | NLP read-only query handler (no DB writes) |

### 4. Email AI Layer (`jobs/email_ai.py`)

- `extract_email_text()` — strip HTML, tracking pixels, whitespace
- `parse_email_with_ai()` — classify intent + extract fields
- `find_matching_job()` — fuzzy company matching with rapidfuzz

### 5. Integration Points

- `jobs/telegram_views.py` — add catch-all `_route_freeform_message()` 
- `jobs/telegram_parser.py` — unchanged (existing slash commands)
- `jobs/management/commands/process_emails.py` — use AI parsing layer

---

## Configuration

### Environment Variables

```env
# AI Layer
AI_PROVIDER=openai          # openai, cerebras, nvidia, openrouter, gemini
AI_API_KEY=sk-...
AI_MODEL=gpt-4o-mini
EMAIL_AI_CONFIDENCE_THRESHOLD=0.6
```

### Settings (`config/settings.py`)

```python
AI_PROVIDER = env("AI_PROVIDER", default="openai")
AI_API_KEY = env("AI_API_KEY", default="")
AI_MODEL = env("AI_MODEL", default="gpt-4o-mini")
EMAIL_AI_CONFIDENCE_THRESHOLD = float(env("EMAIL_AI_CONFIDENCE_THRESHOLD", default="0.6"))
```

---

## Data Flow

### Telegram Freeform Message

1. User sends non-slash message (e.g., "Just applied to SRE at Google")
2. `_route_freeform_message()` detects no slash command
3. `parse_telegram_message()` calls LLM with system prompt
4. LLM returns `TelegramParseResult` with intent + data
5. If `add_job` → call `services.upsert_job()`
6. If `update_job` → find job by company, update status
7. If `query` → call `handle_nlp_query()` → return filtered job list
8. Send Telegram reply

### Email Processing

1. Fetch raw email from IMAP
2. `extract_email_text()` → (subject, clean_body)
3. `parse_email_with_ai()` → `EmailParseResult`
4. If confidence < threshold or intent="unrelated" → skip
5. If intent="new_application" → `upsert_job()`
6. If intent in (interview_invite, offer, rejection) → find matching job, update status

---

## Error Handling

- **Low confidence emails** — skipped with logging
- **No matching job for update** — graceful fallback with user message
- **URL fetch failure** — continue without page content
- **LLM failures** — return error message to user, don't crash

---

## Testing Strategy

- Unit tests for schema validation
- Mock-based tests for LLM parsing (simulate responses)
- Integration tests for Telegram webhook flow
- Email parser tests with sample recruiter emails

---

## Cost Management

At `gpt-4o-mini` pricing:
- Telegram parse: ~$0.00009
- URL scrape + parse: ~$0.00033
- Email classification: ~$0.00026
- NLP query: ~$0.00005

Optional circuit breaker with Django cache for daily call limits.

---

## File Changes Summary

| File | Action | Purpose |
|------|--------|---------|
| `jobs/llm_client.py` | New | Multi-provider LLM client factory |
| `jobs/ai_schemas.py` | New | Pydantic models for AI outputs |
| `jobs/telegram_ai.py` | New | URL fetch + freeform message parsing |
| `jobs/telegram_query.py` | New | NLP read-only query handler |
| `jobs/email_ai.py` | New | Email cleaner + AI classifier |
| `jobs/telegram_views.py` | Modified | Add catch-all routing |
| `config/settings.py` | Modified | Add AI settings |
| `pyproject.toml` | Modified | Add dependencies |
| `tests/test_ai_parsing.py` | New | Unit tests |

---

## Dependencies

```toml
instructor>=1.0.0
trafilatura>=1.8.0
beautifulsoup4>=4.12.0
rapidfuzz>=3.0.0
```
