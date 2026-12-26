# AI Command Palette Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Bring AI-native features from Telegram into the web UI as a command palette. Users can use natural language commands like "Applied to SRE at Google" or "Show me all interview stage jobs" directly in the browser.

**Architecture:** 
- Server-side AI processing using shared `ai_service.py` that reuses the Telegram 3-stage pipeline
- Two API endpoints: `/api/ai/command/` (parse) and `/api/ai/execute/` (confirm)
- Vanilla JavaScript command palette component with Cmd/Ctrl+K hotkey
- Confirmation modal for write operations, immediate execution for read operations

**Tech Stack:** Django, Django REST Framework, HTMX, Vanilla JavaScript

---

## Task 1: Create shared AI service layer (`jobs/ai_service.py`)

**Files:**
- Create: `jobs/ai_service.py`
- Test: `tests/test_ai_service.py`

**Step 1: Write the failing test**

```python
# tests/test_ai_service.py
import pytest
from unittest.mock import Mock, patch
from jobs.ai_service import parse_command, _classify_intent, _extract_job_data

@pytest.mark.django_db
class TestAIService:
    def test_parse_command_add_job(self, user):
        """Test that parse_command returns parsed job data for add_job intent"""
        with patch('jobs.ai_service.get_llm_client') as mock_client:
            mock_instance = Mock()
            mock_instance.chat.completions.create.return_value = Mock(
                intent=TelegramIntent.ADD_JOB,
                confidence=0.8,
                reasoning="User reporting new job application",
                target_company="Google",
                target_title="SRE"
            )
            mock_client.return_value = mock_instance
            
            result = parse_command("Applied to SRE at Google", user)
            
            assert result['status'] == 'ready'
            assert result['intent'] == 'add_job'
            assert result['data']['company'] == 'Google'
            assert result['data']['title'] == 'SRE'
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ai_service.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'jobs.ai_service'"

**Step 3: Write minimal implementation**

```python
# jobs/ai_service.py
import logging
from typing import Optional
from django.conf import settings
from jobs.ai_schemas import (
    IntentClassification,
    JobUpsertPayload,
    NotePayload,
    JobUpdatePayload,
    TelegramIntent,
    TelegramParseResult,
)
from jobs.llm_client import get_llm_client

logger = logging.getLogger(__name__)

# Reuse prompts from telegram_ai.py
INTENT_SYSTEM = """You are a job tracker assistant. Classify the user's intent.

Intents:
- add_job: User is REPORTING a NEW job application they submitted or found.
- add_note: User wants to ADD A NOTE or COMMENT to an EXISTING job application.
- update_job: User wants to CHANGE THE STATUS of an existing application.
- query: User is ASKING A QUESTION about their applications.
- list_jobs: User wants to SEE or LIST their applications.
- unknown: Cannot determine determine intent clearly.

CRITICAL DISTINCTIONS:
- "Add note" / "Note for" / "Note on" → add_note (NOT add_job)
- "Applied to X" / "Just applied" → add_job
- "Got rejected" / "Got an offer" → update_job

Also extract the target company name and job title if mentioned."""

ADD_JOB_SYSTEM = """You are a job tracker data extractor.
The user is reporting a new job application. Extract structured job data.
Be precise with company names and job titles."""

ADD_NOTE_SYSTEM = """You are a job tracker data extractor.
The user wants to add a note to an existing job application.
Extract ONLY the note content."""

UPDATE_JOB_SYSTEM = """You are a job tracker data extractor.
The user is reporting a status change on an existing job application.
Valid statuses: saved, applied, assessment, interview, offer, rejected, ghosted, archived."""

QUERY_SYSTEM = """You are a job tracker query parser.
Rephrase the user's question as a clear, specific query about their job applications."""


def _classify_intent(message_text: str, client, model: str) -> IntentClassification:
    """Stage 1: Classify user intent with confidence scoring."""
    try:
        result = client.chat.completions.create(
            model=model,
            response_model=IntentClassification,
            messages=[
                {"role": "system", "content": INTENT_SYSTEM},
                {"role": "user", "content": message_text},
            ],
            temperature=0.1,
            max_retries=2,
        )
        logger.info(
            "ai_service.classify_intent intent=%s confidence=%.2f",
            result.intent.value,
            result.confidence,
        )
        return result
    except Exception as e:
        logger.error("ai_service.classify_intent_failed error=%s", e)
        return IntentClassification(
            intent=TelegramIntent.UNKNOWN,
            confidence=0.0,
            reasoning=f"LLM call failed: {e}",
            target_company=None,
            target_title=None,
        )


def _extract_job_data(message_text: str, client, model: str) -> JobUpsertPayload:
    """Stage 3 for ADD_JOB: Extract structured job data."""
    return client.chat.completions.create(
        model=model,
        response_model=JobUpsertPayload,
        messages=[
            {"role": "system", "content": ADD_JOB_SYSTEM},
            {"role": "user", "content": message_text},
        ],
        temperature=0.3,
        max_retries=2,
    )


def _extract_note_data(message_text: str, client, model: str) -> NotePayload:
    """Stage 3 for ADD_NOTE: Extract note content."""
    return client.chat.completions.create(
        model=model,
        response_model=NotePayload,
        messages=[
            {"role": "system", "content": ADD_NOTE_SYSTEM},
            {"role": "user", "content": message_text},
        ],
        temperature=0.3,
        max_retries=2,
    )


def _extract_update_data(message_text: str, client, model: str) -> JobUpdatePayload:
    """Stage 3 for UPDATE_JOB: Extract status change data."""
    return client.chat.completions.create(
        model=model,
        response_model=JobUpdatePayload,
        messages=[
            {"role": "system", "content": UPDATE_JOB_SYSTEM},
            {"role": "user", "content": message_text},
        ],
        temperature=0.3,
        max_retries=2,
    )


def _extract_query_text(message_text: str, client, model: str) -> str:
    """Stage 3 for QUERY: Rephrase as structured query."""
    class QueryRephrase:
        rephrased: str
    
    result = client.chat.completions.create(
        model=model,
        response_model=QueryRephrase,
        messages=[
            {"role": "system", "content": QUERY_SYSTEM},
            {"role": "user", "content": message_text},
        ],
        temperature=0.1,
        max_retries=2,
    )
    return result.rephrased


def parse_command(message: str, user) -> dict:
    """
    Main entry point for UI command parsing.
    Returns dict with status, intent, and data.
    
    Stage 1: Intent classification
    Stage 2: Fuzzy job matching (if needed)
    Stage 3: Data extraction (intent-specific)
    """
    if not hasattr(settings, 'AI_ENABLED') or not settings.AI_ENABLED:
        return {"status": "ai_disabled", "error": "AI features are not enabled"}
    
    client = get_llm_client()
    model = settings.AI_MODEL
    
    classification = _classify_intent(message, client, model)
    
    if classification.confidence < 0.5:
        return {
            "status": "low_confidence",
            "confidence": classification.confidence,
            "reasoning": classification.reasoning,
        }
    
    intent = classification.intent
    
    try:
        if intent == TelegramIntent.ADD_JOB:
            job_data = _extract_job_data(message, client, model)
            return {
                "status": "ready",
                "intent": "add_job",
                "data": {
                    "title": job_data.title,
                    "company": job_data.company,
                    "source": job_data.source,
                    "status": job_data.status.value if job_data.status else "applied",
                    "url": job_data.url,
                    "location": job_data.location,
                    "salary": job_data.salary,
                    "notes": job_data.notes,
                }
            }
        
        elif intent == TelegramIntent.ADD_NOTE:
            from jobs.services import find_job_fuzzy
            job = find_job_fuzzy(user, classification.target_company, classification.target_title)
            if not job:
                suggestions = _get_job_suggestions(user, classification.target_company)
                return {
                    "status": "job_not_found",
                    "target_company": classification.target_company,
                    "suggestions": suggestions,
                }
            note_data = _extract_note_data(message, client, model)
            return {
                "status": "ready",
                "intent": "add_note",
                "job_id": str(job.id),
                "job_title": job.title,
                "job_company": job.company,
                "data": {"note_text": note_data.note_text}
            }
        
        elif intent == TelegramIntent.UPDATE_JOB:
            from jobs.services import find_job_fuzzy
            job = find_job_fuzzy(user, classification.target_company, classification.target_title)
            if not job:
                suggestions = _get_job_suggestions(user, classification.target_company)
                return {
                    "status": "job_not_found",
                    "target_company": classification.target_company,
                    "suggestions": suggestions,
                }
            update_data = _extract_update_data(message, client, model)
            return {
                "status": "ready",
                "intent": "update_job",
                "job_id": str(job.id),
                "job_title": job.title,
                "job_company": job.company,
                "data": {
                    "new_status": update_data.new_status.value if update_data.new_status else None,
                    "note_text": update_data.note_text
                }
            }
        
        elif intent == TelegramIntent.QUERY:
            query_text = _extract_query_text(message, client, model)
            results = _execute_query(user, query_text)
            return {
                "status": "ready",
                "intent": "query",
                "query_text": query_text,
                "results": results
            }
        
        else:
            return {
                "status": "unknown",
                "intent": intent.value,
                "confidence": classification.confidence,
            }
    
    except Exception as e:
        logger.error("ai_service.parse_command_failed error=%s", e)
        return {"status": "error", "error": str(e)}


def _get_job_suggestions(user, company_partial: str) -> list:
    """Get job suggestions for ambiguous matches."""
    from jobs.models import Job
    from rapidfuzz import fuzz
    
    jobs = Job.objects.filter(user=user)[:10]
    suggestions = []
    for job in jobs:
        score = fuzz.ratio(company_partial.lower(), job.company.lower())
        if score > 60:
            suggestions.append({
                "id": str(job.id),
                "company": job.company,
                "title": job.title,
                "status": job.status,
                "score": score
            })
    return sorted(suggestions, key=lambda x: x['score'], reverse=True)[:5]


def _execute_query(user, query_text: str) -> list:
    """Execute a natural language query and return results."""
    from jobs.models import Job
    
    # Simple keyword-based query execution
    # For full NLP, reuse telegram_query.py logic
    query_lower = query_text.lower()
    qs = Job.objects.filter(user=user)
    
    # Status keywords
    status_map = {
        "interview": "interview",
        "offer": "offer",
        "rejected": "rejected",
        "assessment": "assessment",
        "applied": "applied",
        "saved": "saved",
        "ghosted": "ghosted",
    }
    for keyword, status in status_map.items():
        if keyword in query_lower:
            qs = qs.filter(status=status)
    
    # Limit results
    limit = 5
    if "all" in query_lower or "every" in query_lower:
        limit = 20
    
    jobs = list(qs[:limit].values("id", "title", "company", "status", "updated_at"))
    return jobs
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ai_service.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add jobs/ai_service.py tests/test_ai_service.py
git commit -m "feat: add shared AI service layer for command parsing"
```

---

## Task 2: Create API endpoints (`jobs/views_api.py`)

**Files:**
- Create: `jobs/views_api.py`
- Modify: `jobs/urls.py`
- Test: `tests/test_views_api.py`

**Step 1: Write the failing test**

```python
# tests/test_views_api.py
import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from unittest.mock import patch

@pytest.mark.django_db
class TestAICommandAPI:
    def test_ai_command_requires_auth(self):
        """Test that unauthenticated requests are rejected"""
        client = APIClient()
        response = client.post('/api/ai/command/', {'message': 'test'})
        assert response.status_code == 403
    
    def test_ai_command_returns_parsed_result(self, user):
        """Test that command returns parsed result"""
        client = APIClient()
        client.force_authenticate(user=user)
        
        with patch('jobs.views_api.parse_command') as mock_parse:
            mock_parse.return_value = {
                'status': 'ready',
                'intent': 'add_job',
                'data': {'title': 'SRE', 'company': 'Google'}
            }
            response = client.post('/api/ai/command/', {'message': 'Applied to SRE at Google'})
            
            assert response.status_code == 200
            assert response.data['status'] == 'ready'
            assert response.data['intent'] == 'add_job'
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_views_api.py::TestAICommandAPI::test_ai_command_requires_auth -v`
Expected: FAIL with "No URL configured"

**Step 3: Write minimal implementation**

```python
# jobs/views_api.py
import logging
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .ai_service import parse_command

logger = logging.getLogger(__name__)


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
    Body: {"intent": "add_job", "data": {...}, "job_id": "..."}
    """
    intent = request.data.get("intent")
    data = request.data.get("data", {})
    job_id = request.data.get("job_id")
    
    if intent == "add_job":
        from jobs.services import upsert_job
        job = upsert_job(request.user, data)
        return Response({"status": "success", "job_id": str(job.id)})
    
    elif intent == "add_note":
        from jobs.services import add_note_to_job
        add_note_to_job(job_id, data.get("note_text", ""))
        return Response({"status": "success"})
    
    elif intent == "update_job":
        from jobs.services import update_job_status
        update_job_status(job_id, data.get("new_status"), data.get("note_text"))
        return Response({"status": "success"})
    
    return Response({"error": "Invalid intent"}, status=400)
```

**Step 4: Add URL routes**

```python
# jobs/urls.py - add to urlpatterns
path('api/ai/command/', views_api.ai_command, name='ai_command'),
path('api/ai/execute/', views_api.ai_execute, name='ai_execute'),
```

**Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_views_api.py -v`
Expected: PASS

**Step 6: Commit**

```bash
git add jobs/views_api.py jobs/urls.py tests/test_views_api.py
git commit -m "feat: add AI command and execute API endpoints"
```

---

## Task 3: Refactor Telegram to use shared service

**Files:**
- Modify: `jobs/telegram_ai.py`

**Step 1: Write the failing test**

```python
# Add to tests/test_telegram_ai.py
def test_telegram_uses_shared_service():
    """Test that telegram_ai imports from ai_service"""
    from jobs import telegram_ai
    # Should import and use ai_service functions
    assert hasattr(telegram_ai, 'ai_service')
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_telegram_ai.py::test_telegram_uses_shared_service -v`
Expected: FAIL (telegram_ai doesn't use ai_service yet)

**Step 3: Refactor telegram_ai.py to use shared service**

```python
# jobs/telegram_ai.py - refactored
import logging
import re
import threading
import time
from typing import Optional
from pydantic import BaseModel
from .ai_schemas import (
    IntentClassification,
    JobUpsertPayload,
    NotePayload,
    JobUpdatePayload,
    TelegramIntent,
    TelegramParseResult,
)
from .ai_service import (
    _classify_intent,
    _extract_job_data,
    _extract_note_data,
    _extract_update_data,
    _extract_query_text,
)

logger = logging.getLogger(__name__)

URL_PATTERN = re.compile(r"https?://\S+")
CONFIDENCE_THRESHOLD = 0.5

# ... (keep chat history management, unchanged)
_chat_history: dict[str, list[tuple[str, str, float]]] = {}
_chat_history_lock = threading.Lock()
_chat_history_ttl = 3600
_message_count = 0
MAX_HISTORY = 5


def _add_to_history(chat_id: str, role: str, content: str):
    """Add a message to conversation history."""
    global _message_count
    with _chat_history_lock:
        if chat_id not in _chat_history:
            _chat_history[chat_id] = []
        _chat_history[chat_id].append((role, content, time.time()))
        if len(_chat_history[chat_id]) > MAX_HISTORY:
            _chat_history[chat_id] = _chat_history[chat_id][-MAX_HISTORY:]


def _cleanup_old_histories():
    """Remove expired chat histories to prevent memory leaks."""
    global _message_count
    with _chat_history_lock:
        now = time.time()
        expired_chats = [
            chat_id
            for chat_id, messages in _chat_history.items()
            if not messages or (now - messages[-1][2]) > _chat_history_ttl
        ]
        for chat_id in expired_chats:
            del _chat_history[chat_id]


def _get_context(chat_id: str) -> str:
    """Get formatted conversation context for a chat."""
    with _chat_history_lock:
        if chat_id not in _chat_history or not _chat_history[chat_id]:
            return ""
        lines = ["Recent conversation:"]
        for role, content, _ in _chat_history[chat_id]:
            lines.append(f"{role}: {content[:200]}")
        return "\n".join(lines)


def _fetch_url_text(url: str) -> Optional[str]:
    """Fetch a job posting URL and return clean text."""
    try:
        import trafilatura

        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            text = trafilatura.extract(
                downloaded, include_links=False, include_images=False
            )
            return text[:4000] if text else None
    except Exception as e:
        logger.warning(f"URL fetch failed for {url}: {e}")
    return None


def ai_parse_telegram_message(
    message_text: str, instructor_client, model: str, chat_id: str = ""
) -> TelegramParseResult:
    """
    Multi-stage Telegram message parser.
    Stage 1: Classify intent (low temperature, confidence scoring)
    Stage 2: Job matching (deterministic — handled by caller)
    Stage 3: Data extraction (intent-specific schema + prompt)
    """
    if chat_id:
        _add_to_history(chat_id, "user", message_text)
        global _message_count
        _message_count += 1
        if _message_count >= 100:
            _message_count = 0
            _cleanup_old_histories()

    url_match = URL_PATTERN.search(message_text)
    page_text = None
    if url_match:
        page_text = _fetch_url_text(url_match.group(0))

    # Get context for classification
    context = message_text
    history_context = _get_context(chat_id)
    if history_context:
        context = f"{history_context}\n\nCurrent message: {message_text}"
    
    if page_text:
        url = url_match.group(0) if url_match else ""
        context = f"URL: {url}\nPage content:\n{page_text}\n\nUser's message: {message_text}"
        if history_context:
            context = f"{history_context}\n\n{context}"

    # Stage 1: Use shared classify_intent but with context
    classification = _classify_intent(context, instructor_client, model)

    if classification.confidence < CONFIDENCE_THRESHOLD:
        logger.warning(
            "telegram.ai.low_confidence intent=%s confidence=%.2f",
            classification.intent.value,
            classification.confidence,
        )
        return TelegramParseResult(
            intent=TelegramIntent.UNKNOWN,
            confidence=classification.confidence,
        )

    intent = classification.intent

    try:
        if intent == TelegramIntent.ADD_JOB:
            job_data = _extract_job_data(message_text, instructor_client, model)
            logger.info(
                "telegram.ai.stage3_extract_job title=%s company=%s",
                job_data.title,
                job_data.company,
            )
            return TelegramParseResult(
                intent=intent,
                confidence=classification.confidence,
                target_company=classification.target_company,
                target_title=classification.target_title,
                job_data=job_data,
            )

        elif intent == TelegramIntent.ADD_NOTE:
            note_data = _extract_note_data(message_text, instructor_client, model)
            logger.info(
                "telegram.ai.stage3_extract_note text=%s",
                note_data.note_text[:100] if note_data.note_text else "empty",
            )
            return TelegramParseResult(
                intent=intent,
                confidence=classification.confidence,
                target_company=classification.target_company,
                target_title=classification.target_title,
                note_data=note_data,
            )

        elif intent == TelegramIntent.UPDATE_JOB:
            update_data = _extract_update_data(message_text, instructor_client, model)
            logger.info(
                "telegram.ai.stage3_extract_update status=%s",
                update_data.new_status
            )
            return TelegramParseResult(
                intent=intent,
                confidence=classification.confidence,
                target_company=classification.target_company,
                target_title=classification.target_title,
                update_data=update_data,
            )

        elif intent in (TelegramIntent.QUERY, TelegramIntent.LIST_JOBS):
            query_text = _extract_query_text(message_text, instructor_client, model)
            logger.info("telegram.ai.stage3_extract_query text=%s", query_text[:100])
            return TelegramParseResult(
                intent=intent,
                confidence=classification.confidence,
                query_text=query_text,
            )

        else:
            return TelegramParseResult(
                intent=TelegramIntent.UNKNOWN,
                confidence=classification.confidence,
            )

    except Exception as e:
        logger.error("telegram.ai.stage3_failed intent=%s error=%s", intent.value, e)
        return TelegramParseResult(
            intent=TelegramIntent.UNKNOWN,
            confidence=0.0,
        )
```

**Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_telegram_ai.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add jobs/telegram_ai.py
git commit -m "refactor: use shared ai_service in telegram_ai module"
```

---

## Task 4: Create frontend command palette

**Files:**
- Create: `jobs/static/js/command-palette.js`
- Create: `templates/jobs/components/command-palette.html`
- Modify: `templates/base.html`

**Step 1: Write the component (no tests needed for JS)**

```javascript
// jobs/static/js/command-palette.js
class CommandPalette {
    constructor() {
        this.palette = document.getElementById('command-palette');
        this.input = document.getElementById('ai-input');
        this.loadingState = document.getElementById('ai-loading');
        this.confirmationModal = document.getElementById('ai-confirmation');
        this.resultsDiv = document.getElementById('ai-results');
        this.errorDiv = document.getElementById('ai-error');
        
        this.pendingAction = null;
        
        this.bindEvents();
    }
    
    bindEvents() {
        // Open palette: Cmd/Ctrl + K
        document.addEventListener('keydown', (e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
                e.preventDefault();
                this.open();
            }
        });
        
        // Close palette: Escape
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && this.palette.classList.contains('flex')) {
                this.close();
            }
        });
        
        // Submit on Enter
        this.input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                this.submitInput();
            }
        });
        
        // Confirm/Cancel buttons
        document.getElementById('confirm-btn')?.addEventListener('click', () => this.executeAction());
        document.getElementById('cancel-btn')?.addEventListener('click', () => this.close());
        
        // Click outside to close
        this.palette?.querySelector('[data-close]')?.addEventListener('click', () => this.close());
    }
    
    open() {
        this.palette.classList.remove('hidden');
        this.palette.classList.add('flex');
        this.input.focus();
        this.reset();
    }
    
    close() {
        this.palette.classList.add('hidden');
        this.palette.classList.remove('flex');
        this.input.value = '';
    }
    
    reset() {
        this.pendingAction = null;
        this.hideAll();
    }
    
    hideAll() {
        this.loadingState?.classList.add('hidden');
        this.confirmationModal?.classList.add('hidden');
        this.resultsDiv?.classList.add('hidden');
        this.errorDiv?.classList.add('hidden');
    }
    
    showLoading() {
        this.hideAll();
        this.loadingState?.classList.remove('hidden');
    }
    
    hideLoading() {
        this.loadingState?.classList.add('hidden');
    }
    
    async submitInput() {
        const message = this.input.value.trim();
        if (!message) return;
        
        this.showLoading();
        
        try {
            const response = await fetch('/api/ai/command/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': this.getCSRFToken()
                },
                body: JSON.stringify({message})
            });
            
            const result = await response.json();
            this.handleResult(result);
        } catch (error) {
            this.showError('Failed to process command. Please try again.');
        }
    }
    
    handleResult(result) {
        this.hideLoading();
        
        switch (result.status) {
            case 'ready':
                if (['add_job', 'add_note', 'update_job'].includes(result.intent)) {
                    this.showConfirmation(result);
                } else if (result.intent === 'query') {
                    this.showResults(result.results);
                }
                break;
            
            case 'low_confidence':
                this.showError("I didn't understand that. Try: 'applied to [company]' or 'show me [filter]'");
                break;
            
            case 'job_not_found':
                this.showError(`Couldn't find job matching "${result.target_company}"`);
                if (result.suggestions?.length > 0) {
                    this.showSuggestions(result.suggestions);
                }
                break;
            
            case 'unknown':
                this.showError('Unknown command. Please try again.');
                break;
            
            case 'error':
                this.showError(result.error || 'An error occurred.');
                break;
                
            case 'ai_disabled':
                this.showError('AI features are not enabled. Please contact admin.');
                break;
        }
    }
    
    showConfirmation(result) {
        this.pendingAction = result;
        const message = this.formatConfirmationMessage(result);
        document.getElementById('confirmation-message').textContent = message;
        this.hideAll();
        this.confirmationModal?.classList.remove('hidden');
    }
    
    formatConfirmationMessage(result) {
        const {intent, data, job_title, job_company} = result;
        
        if (intent === 'add_job') {
            return `Create job: ${data.title} at ${data.company} (${data.status})`;
        } else if (intent === 'add_note') {
            return `Add note to ${job_title} @ ${job_company}: "${data.note_text}"`;
        } else if (intent === 'update_job') {
            return `Update ${job_title} @ ${job_company} status to: ${data.new_status}`;
        }
    }
    
    async executeAction() {
        if (!this.pendingAction) return;
        
        try {
            const response = await fetch('/api/ai/execute/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': this.getCSRFToken()
                },
                body: JSON.stringify(this.pendingAction)
            });
            
            const result = await response.json();
            
            if (result.status === 'success') {
                this.showSuccess();
                // Reload to show new data
                setTimeout(() => window.location.reload(), 1000);
            } else {
                this.showError(result.error || 'Failed to execute action.');
            }
        } catch (error) {
            this.showError('Failed to execute action.');
        }
    }
    
    showResults(results) {
        this.hideAll();
        
        if (!results || results.length === 0) {
            this.resultsDiv.innerHTML = '<p class="text-gray-500">No results found.</p>';
            this.resultsDiv.classList.remove('hidden');
            return;
        }
        
        const statusEmoji = {
            'saved': '⭐',
            'applied': '📤',
            'assessment': '📝',
            'interview': '🗓️',
            'offer': '🎉',
            'rejected': '❌',
            'ghosted': '👻',
            'archived': '📦',
        };
        
        let html = '<ul class="space-y-2">';
        for (const job of results) {
            const emoji = statusEmoji[job.status] || '•';
            html += `
                <li class="p-3 bg-gray-50 dark:bg-gray-800 rounded">
                    <div class="font-medium">${emoji} ${job.title} @ ${job.company}</div>
                    <div class="text-sm text-gray-500">Status: ${job.status}</div>
                </li>
            `;
        }
        html += '</ul>';
        
        this.resultsDiv.innerHTML = html;
        this.resultsDiv.classList.remove('hidden');
    }
    
    showError(message) {
        this.hideAll();
        document.getElementById('error-message').textContent = message;
        this.errorDiv?.classList.remove('hidden');
    }
    
    showSuggestions(suggestions) {
        const list = document.getElementById('suggestion-list');
        if (!list) return;
        
        list.innerHTML = suggestions.map(s => 
            `<li>${s.title} @ ${s.company} (${s.status})</li>`
        ).join('');
        
        document.getElementById('suggestions')?.classList.remove('hidden');
    }
    
    showSuccess() {
        // Simple success feedback
        alert('Action completed successfully!');
        this.close();
    }
    
    getCSRFToken() {
        const name = 'csrftoken';
        let cookieValue = null;
        if (document.cookie && document.cookie !== '') {
            const cookies = document.cookie.split(';');
            for (let i = 0; i < cookies.length; i++) {
                const cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + '=')) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }
}

// Auto-initialize
document.addEventListener('DOMContentLoaded', () => {
    window.commandPalette = new CommandPalette();
});
```

**Step 2: Create HTML component**

```html
<!-- templates/jobs/components/command-palette.html -->
{% load static %}

<div id="command-palette" class="fixed inset-0 z-50 hidden" role="dialog" aria-modal="true">
    <div class="fixed inset-0 bg-black/50 backdrop-blur-sm" data-close></div>
    <div class="fixed top-1/4 left-1/2 -translate-x-1/2 w-full max-w-2xl">
        <div class="bg-white dark:bg-gray-900 rounded-lg shadow-2xl overflow-hidden border border-gray-200 dark:border-gray-700">
            <!-- Input -->
            <div class="p-4 border-b border-gray-200 dark:border-gray-700">
                <input type="text" 
                       id="ai-input"
                       class="w-full text-lg bg-transparent border-none focus:outline-none placeholder-gray-400"
                       placeholder="Try: 'Applied to SRE at Google' or 'Show my interview stage jobs'"
                       autocomplete="off">
                <div class="text-xs text-gray-500 mt-1">
                    Press Enter to submit · Esc to close · Cmd+K to open
                </div>
            </div>
            
            <!-- Loading State -->
            <div id="ai-loading" class="hidden p-8 text-center text-gray-500">
                <div class="animate-spin w-6 h-6 border-2 border-blue-500 border-t-transparent rounded-full mx-auto"></div>
                <p class="mt-2 text-sm">Processing...</p>
            </div>
            
            <!-- Confirmation Modal (for write operations) -->
            <div id="ai-confirmation" class="hidden p-6">
                <div class="text-sm text-gray-600 dark:text-gray-400 mb-4" id="confirmation-message">
                    <!-- Dynamic text -->
                </div>
                <div class="flex gap-3">
                    <button id="confirm-btn" class="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors">
                        Confirm
                    </button>
                    <button id="cancel-btn" class="px-4 py-2 bg-gray-200 dark:bg-gray-700 text-gray-700 dark:text-gray-300 rounded-lg hover:bg-gray-300 dark:hover:bg-gray-600 transition-colors">
                        Cancel
                    </button>
                </div>
            </div>
            
            <!-- Results (for query operations) -->
            <div id="ai-results" class="hidden max-h-96 overflow-y-auto p-4">
                <!-- Dynamic results -->
            </div>
            
            <!-- Error State -->
            <div id="ai-error" class="hidden p-6 text-red-600 dark:text-red-400">
                <div id="error-message"></div>
                <div id="suggestions" class="mt-2 text-sm text-gray-500 hidden">
                    <p class="font-medium">Did you mean:</p>
                    <ul id="suggestion-list" class="list-disc list-inside mt-1"></ul>
                </div>
            </div>
        </div>
    </div>
</div>
```

**Step 3: Integrate with base template**

```html
<!-- In templates/base.html, add before </body> -->
{% block extra_js %}
    <script src="{% static 'js/command-palette.js' %}"></script>
{% endblock %}

{% include 'jobs/components/command-palette.html' %}
```

**Step 4: Commit**

```bash
git add jobs/static/js/command-palette.js templates/jobs/components/command-palette.html
git commit -m "feat: add command palette frontend component"
```

---

## Task 5: Integration testing

**Step 1: Run all tests**

```bash
python -m pytest tests/ -v
```

**Step 2: Manual testing checklist**

- [ ] Press Cmd/Ctrl+K to open palette
- [ ] Type "Applied to SRE at Google" → Should show confirmation
- [ ] Confirm → Job should appear in Kanban
- [ ] Type "Add note on Google: phone screen today" → Should show confirmation
- [ ] Confirm → Note should appear in job detail
- [ ] Type "Show me all interview stage jobs" → Should show results immediately
- [ ] Type garbage → Should show error message

**Step 3: Commit**

```bash
git commit -m "test: verify AI command palette integration"
```

---

## Plan Complete

**Plan complete and saved to `docs/plans/2025-04-07-ai-command-palette-implementation.md`.**

**Two execution options:**

**1. Subagent-Driven (this session)** - I dispatch fresh subagent per task, review between tasks, fast iteration

**2. Parallel Session (separate)** - Open new session with executing-plans, batch execution with checkpoints

**Which approach?**