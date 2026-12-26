# AI Layer Fix — Implementation Plan

**Date:** 2026-04-07  
**Status:** Approved  
**Scope:** P0 + P1 + P2 + Conversation Context

---

## Problem Summary

The AI layer's intent classification is broken: "Add a note on Job X" creates a new job instead of adding a note.

### Root Causes (by Priority)

| Priority | Bug | Location |
|----------|-----|----------|
| P0 | Missing `ADD_NOTE` intent | ai_schemas.py:34-38 |
| P0 | System prompt biases toward ADD_JOB | telegram_ai.py:27-36 |
| P0 | Single-step classify+extract, no confidence gating | telegram_ai.py:63-71 |
| P0 | No confidence score in output | ai_schemas.py:41-50 |
| P1 | update_job bypasses upsert_job (no applied_at logic) | telegram_views.py:131-164 |
| P1 | process_emails bypasses upsert_job | process_emails.py:127-188 |
| P1 | update_job requires status change (note-only fails) | telegram_views.py:141 |
| P1 | No fuzzy match for update_job | telegram_views.py:136 |
| P2 | No LLM timeout | llm_client.py:32 |
| P2 | No conversation context | Each message parsed in isolation |

---

## Design Overview

### Architecture: 3-Stage Pipeline

```
User Message → Stage 1: Intent Classification → Stage 2: Job Matching → Stage 3: Data Extraction
```

**Stage 1:** Classify intent with confidence score (new `IntentClassification` schema)
- If confidence < 0.5 → return UNKNOWN immediately
- Extract target_company/target_title for downstream matching

**Stage 2:** Find target job (deterministic, handled by caller)
- Use `find_job_fuzzy()` for note/update operations

**Stage 3:** Extract data using intent-specific schemas
- ADD_JOB → JobUpsertPayload
- ADD_NOTE → NotePayload  
- UPDATE_JOB → JobUpdatePayload
- QUERY/LIST_JOBS → QueryRephrase

### New Intents

```python
class TelegramIntent(str, Enum):
    ADD_JOB = "add_job"
    ADD_NOTE = "add_note"      # NEW
    UPDATE_JOB = "update_job"
    QUERY = "query"
    LIST_JOBS = "list_jobs"    # NEW
    UNKNOWN = "unknown"
```

### Conversation Context

- In-memory `dict[chat_id, list[Message]]` — no persistence
- Store last 5 messages per chat_id
- Prepend formatted context to user message in Stage 1
- Auto-trim oldest when >5 messages

---

## Changes by File

### 1. ai_schemas.py

- Add `ADD_NOTE`, `LIST_JOBS` to `TelegramIntent`
- Add `IntentClassification` (Stage 1 output)
- Add `NotePayload`, `JobUpdatePayload` (Stage 3 payloads)
- Add `confidence` to `TelegramParseResult`
- Add `target_company`, `target_title` to `TelegramParseResult`

### 2. telegram_ai.py

- Rewrite as 3-stage pipeline
- Stage-specific system prompts
- URL fetching in Stage 1
- Confidence threshold gating (0.5)

### 3. services.py

- Add `find_job_fuzzy()` using rapidfuzz
- Add `add_note_to_job()` 
- Add `update_job_status()` — handles applied_at logic

### 4. telegram_views.py

- Update `_route_freeform_message` to dispatch on new intents
- Use centralized helpers from services.py

### 5. process_emails.py

- Replace direct `.save()` with `update_job_status()` call

### 6. llm_client.py

- Add `timeout=30.0` to OpenAI client constructor

---

## Testing

### Unit Tests (test_ai_parsing.py)
- Intent classification: ADD_NOTE vs ADD_JOB distinction
- Low confidence returns UNKNOWN
- Update job status change detection

### Integration Tests (test_telegram.py)
- ADD_NOTE intent adds note, NOT new job
- Same job via different platforms = separate entries (dedup unchanged)

### Manual Verification
- "Add note on X" → adds note to existing job
- "Applied to X" → creates job with applied_at
- "Got rejected from X" → updates status via centralized helper

---

## Out of Scope

- LLM fallback provider (automatic failover)
- Persistent conversation history