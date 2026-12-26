# AI Command Palette Design

**Date:** 2025-04-07
**Author:** Sisyphus + User
**Status:** Approved

## Overview

Bring AI-native features from Telegram into the web UI as a command palette. Users will be able to use natural language commands like "Applied to SRE at Google" or "Show me all interview stage jobs" directly in the browser.

## Design Decisions

### UX Approach: Command Palette
- Single global hotkey (Cmd/Ctrl+K) opens modal
- Natural language input field
- Matches Telegram mental model (single conversational interface)

### Scope: Core CRUD + Query (v1)
- `add_job`: Natural language job creation
- `add_note`: Add notes to existing jobs
- `update_job`: Change job status
- `query`: Natural language search/filter

### Architecture: Server-Side Processing
- Reuses existing `telegram_ai.py` 3-stage pipeline
- New shared `ai_service.py` layer
- API endpoints: `/api/ai/command/` (parse) and `/api/ai/execute/` (confirm)
- Keeps LLM API keys secure on server

### UX Pattern: Confirmation Modal for Writes
- Write operations (add_job, add_note, update_job): Show preview modal, user confirms
- Read operations (query):Immediate execution
- Low confidence (<50%): Show error with suggestions
- Job not found: Show similar job suggestions

## Architecture

### Component Diagram

```
┌─────────────────┐         ┌──────────────────┐        ┌─────────────────┐
│   UI Command    │         │   API Endpoint   │        │   AI Service    │
│    Palette      │────────▶│  /api/ai/command │───────▶│  ai_service.py │
│  (JS/HTMX)      │         │   (views_api.py) │        │                 │
└─────────────────┘         └──────────────────┘        └─────────────────┘
                                                              │
                                                              ▼
┌─────────────────┐         ┌──────────────────┐        ┌─────────────────┐
│  Telegram Bot  │         │ telegram_views.py│        │  LLM Provider   │
│                 │────────▶│  (webhook)       │        │  (OpenAI/etc)   │
└─────────────────┘         └──────────────────┘        └─────────────────┘
        ││                           │                            │
        │                           │                            │
        └──────────────────────────┼────────────────────────────┘
                                   │
                                   ▼
                        ┌──────────────────┐
                        │   services.py    │
                        │ (fuzzy_match,    │
                        │  upsert, notes)  │
                        └──────────────────┘
                                   │
                                   ▼
                        ┌──────────────────┐
                        │   Database       │
                        │   (Job, Activity)│
                        └──────────────────┘
```

### Data Flow

1. User types in command palette (e.g., "Applied to SRE at Google")
2. Frontend sends POST to `/api/ai/command/`
3. API calls `ai_service.parse_command(user, message)`
4. `ai_service` runs 3-stage pipeline:
   - Stage 1: `classify_intent()` → IntentClassification
   - Stage 2 (if needed): `find_job_fuzzy()` from `services.py`
   - Stage 3: Extract data (JobUpsertPayload/NotePayload/JobUpdatePayload)
5. API returns JSON result with parsed intent + data
6. Frontend shows confirmation modal (for write ops) or immediate results (for read ops)
7. User confirms → Frontend calls `/api/ai/execute/`

## Backend Changes

### File: `jobs/ai_service.py` (NEW)

**Core Functions:**

```python
def parse_command(message: str, user) -> dict:
    """
    Main entry point for UI command parsing.
    Returns: Intent, confidence, parsed data
    
    Stage 1: Intent classification (reused from telegram_ai.py)
    Stage 2: Fuzzy job matching (if intent needs existing job)
    Stage 3: Data extraction (intent-specific)
    """
    client = get_llm_client()
    model = settings.AI_MODELclassification = _classify_intent(message, client, model)
    
    if classification.confidence <0.5:
        return {"status": "low_confidence", "classification": classification}
    
    # Stage 2 & 3: Route by intent
    if classification.intent == TelegramIntent.ADD_JOB:
        job_data = _extract_job_data(message, client, model)
        return {"status": "ready", "intent": "add_job", "data": job_data}
    
    elif classification.intent == TelegramIntent.ADD_NOTE:
        job = find_job_fuzzy(user, classification.target_company, classification.target_title)
        if not job:
            return {"status": "job_not_found", "suggestions": _get_job_suggestions(user, classification.target_company)}
        note_data = _extract_note_data(message, client, model)
        return {"status": "ready", "intent": "add_note", "job_id": job.id, "data": note_data}
    
    elif classification.intent == TelegramIntent.UPDATE_JOB:
        job = find_job_fuzzy(user, classification.target_company, classification.target_title)
        if not job:
            return {"status": "job_not_found", "suggestions": _get_job_suggestions(user, classification.target_company)}
        update_data = _extract_update_data(message, client, model)
        return {"status": "ready", "intent": "update_job", "job_id": job.id, "data": update_data}
    
    elif classification.intent == TelegramIntent.QUERY:
        query_text = _extract_query_text(message, client, model)
        results = _execute_query(user, query_text)
        return {"status": "ready", "intent": "query", "results": results}
    
    else:
        return {"status": "unknown", "classification": classification}
```

**Key Differences from `telegram_ai.py`:**
- No conversation history (UI is stateless)
- Returns structured dict for JSON API response
- Includes `_get_job_suggestions()` for ambiguous matches
- `_execute_query()` returns formatted results from `telegram_query.py`

### File: `jobs/views_api.py` (NEW)

**API Endpoints:**

```python
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def ai_command(request):
    """
    POST /api/ai/command/
    Body: {"message": "Applied to SRE at Google"}
    Response: {"status": "ready", "intent": "add_job", "data": {...}}
    """
    message = request.data.get("message", "").strip()
    if not message:
        return Response({"error": "Message required"}, status=400)
    
    result = parse_command(message, request.user)
    return Response(result)

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def ai_execute(request):
    """
    Execute a confirmed AI command.
    POST /api/ai/execute/
    Body: {"intent": "add_job", "data": {...}}
    """
    intent = request.data.get("intent")
    data = request.data.get("data")
    job_id = request.data.get("job_id")
    
    if intent == "add_job":
        job = upsert_job(request.user, data)
        return Response({"status": "success", "job_id": str(job.id)})
    
    elif intent == "add_note":
        add_note_to_job(job_id, data["note_text"])
        return Response({"status": "success"})
    
    elif intent == "update_job":
        update_job_status(job_id, data["new_status"], data.get("note_text"))
        return Response({"status": "success"})
    
    return Response({"error": "Invalid intent"}, status=400)
```

### File: `jobs/telegram_ai.py` (MODIFY)

**Refactor to use shared service:**

```python
from .ai_service import parse_command  # NEW: import shared service

def ai_parse_telegram_message(message_text: str, instructor_client, model: str, chat_id: str = "") -> TelegramParseResult:
    # Thin wrapper for Telegram-specific flow
    # Stage 1: Add to conversation history (Telegram-only)
    # Stage 2: Call ai_service.parse_command()
    # Stage 3: Return TelegramParseResult
```

## Frontend Changes

### File: `templates/jobs/components/command-palette.html` (NEW)

Command palette modal component with:
- Input field with placeholder examples
- Loading state
- Confirmation modal (for write operations)
- Results display (for query operations)
- Error state with suggestions

### File: `jobs/static/js/command-palette.js` (NEW)

Vanilla JavaScript component(no framework dependencies):
- Bind hotkey (Cmd/Ctrl+K) to open
- Submit input to `/api/ai/command/`
- Handle response states (ready/low_confidence/job_not_found/unknown)
- Show confirmation modal for write operations
- Execute confirmed actions via `/api/ai/execute/`

### Integration

Add to `templates/base.html`:
```html
{% block extra_js %}
  <script src="{% static 'js/command-palette.js' %}"></script>
  <script>document.addEventListener('DOMContentLoaded', () => new CommandPalette());</script>
{% endblock %}

{% include 'jobs/components/command-palette.html' %}
```

## Error Handling

| Scenario                                | Behavior                                                                       |
| --------------------------------------- | ------------------------------------------------------------------------------ |
| Low confidence (<50%)                   | Show: "I didn't understand. Try: 'applied to [company]' or 'show me [filter]'" |
| Ambiguous company ("applied to Amazon")| Show suggestions: "Amazon Web Services? Amazon Retail? Amazon Prime?"          |
| Missing required field (no company)     | Show: "What company?"                                                          |
| Job not found                           | Show similar job suggestions                                                   |
| Unknown intent                          | Show: "Unknown command. Please try again."                                     |

## Testing Strategy

### Unit Tests

1. **`tests/test_ai_service.py`** (NEW)
   - Test `parse_command()` with various intents
   - Test low confidence handling
   - Test fuzzy job matching
   - Test query execution

2. **`tests/test_views_api.py`** (NEW)
   - Test `/api/ai/command/` endpoint
   - Test `/api/ai/execute/` endpoint
   - Test authentication required
   - Test error responses

### Integration Tests

1. **End-to-end flow:**
   - POST to `/api/ai/command/` with "Applied to SRE at Google"
   - Receive parsed result
   - POST to `/api/ai/execute/` to confirm
   - Verify job created in database

### Manual Testing

1. **Command Palette:**
   - Press Cmd/Ctrl+K to open
   - Test each intent type
   - Test error scenarios
   - Test confirmation modal

## Files to Create/Modify

| File                                           | Action | Purpose                         |
| ---------------------------------------------- | ------ | ------------------------------- |
| `jobs/ai_service.py`                             | NEW    | Shared AI parsing logic         |
| `jobs/views_api.py`                              | NEW    | `/api/ai/command/` endpoint       |
| `jobs/telegram_ai.py`                            | MODIFY | Use `ai_service.py` internally    |
| `jobs/urls.py`                                   | MODIFY | Add API routes                  |
| `jobs/static/js/command-palette.js`              | NEW    | Command palette component       |
| `templates/jobs/components/command-palette.html` | NEW    | Palette HTML                    |
| `jobs/models.py`                                 | MODIFY | Add `extra.last_ai_command` field |
| `tests/test_ai_service.py`                        | NEW    | AI service unit tests            |
| `tests/test_views_api.py`                         | NEW    | API endpoint tests               |

## Migration Strategy

1. **Phase 1:** Create `ai_service.py` and `views_api.py`
2. **Phase 2:** Refactor `telegram_ai.py` to use shared service
3. **Phase 3:** Add frontend components
4. **Phase 4:** Testing and bug fixes
5. **Phase 5:** Deploy and monitor

## Success Criteria

- [ ] Command palette opens with Cmd/Ctrl+K
- [ ] Users can add jobs via natural language
- [ ] Users can add notes to existing jobs
- [ ] Users can update job status
- [ ] Users can query jobs with natural language
- [ ] Error handling works for all edge cases
- [ ] Telegram bot continues to work unchanged
- [ ] All tests pass