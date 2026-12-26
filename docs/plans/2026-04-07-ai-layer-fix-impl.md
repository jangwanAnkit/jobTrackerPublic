# AI Layer Fix — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix broken intent classification so "Add note on Job X" adds a note instead of creating a new job. Implement 3-stage pipeline, confidence gating, fuzzy matching, centralized job update helpers, timeout, and conversation context.

**Architecture:** 3-stage pipeline — Stage 1: Intent classification with confidence scoring → Stage 2: Job matching via fuzzy search → Stage 3: Intent-specific data extraction.

**Tech Stack:** Python, Django, Pydantic, OpenAI/instructor, rapidfuzz, trafilatura

---

## Implementation Tasks

### Task 1: Update ai_schemas.py — Add new intents and schemas

**Files:**
- Modify: `jobs/ai_schemas.py:1-71`

**Step 1: Write the failing test**

Run: `python -m pytest tests/test_ai_parsing.py -v 2>&1 | head -30`
Expected: Current tests pass (no changes yet)

**Step 2: Add new intents and schemas**

Edit `jobs/ai_schemas.py` — Replace the file with:

```python
from pydantic import BaseModel, Field
from typing import Literal, Optional
from enum import Enum


class JobStatus(str, Enum):
    """Mirror of jobs.models.JobStatus to ensure AI can set all valid statuses."""

    SAVED = "saved"
    APPLIED = "applied"
    ASSESSMENT = "assessment"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    GHOSTED = "ghosted"
    ARCHIVED = "archived"


class JobUpsertPayload(BaseModel):
    """Schema for creating or updating a job application."""

    title: str = Field(..., description="Job title / role name")
    company: str = Field(..., description="Company name")
    source: Optional[str] = Field(None, description="Where the job was found")
    status: JobStatus = Field(
        JobStatus.APPLIED, description="Current application status"
    )
    url: Optional[str] = Field(None, description="URL to the job posting")
    location: Optional[str] = Field(None, description="Job location or 'Remote'")
    salary: Optional[str] = Field(None, description="Salary range as a string")
    notes: Optional[str] = Field(None, description="Any additional notes")


class TelegramIntent(str, Enum):
    ADD_JOB = "add_job"
    ADD_NOTE = "add_note"
    UPDATE_JOB = "update_job"
    QUERY = "query"
    LIST_JOBS = "list_jobs"
    UNKNOWN = "unknown"


class IntentClassification(BaseModel):
    """Stage 1: Classify user's intent before extracting data."""

    intent: TelegramIntent
    confidence: float = Field(..., ge=0.0, le=1.0, description="Classification confidence")
    reasoning: str = Field(..., description="Brief explanation of why this intent was chosen")
    target_company: Optional[str] = Field(
        None, description="Company name mentioned in message, if any"
    )
    target_title: Optional[str] = Field(
        None, description="Job title mentioned in message, if any"
    )


class NotePayload(BaseModel):
    """Data extracted when intent is add_note."""

    note_text: str = Field(..., description="The note content to add to the job")


class JobUpdatePayload(BaseModel):
    """Data extracted when intent is update_job."""

    new_status: Optional[JobStatus] = Field(None, description="New status to set")
    note_text: Optional[str] = Field(None, description="Additional notes to append")


class TelegramParseResult(BaseModel):
    """Final assembled result of the multi-stage parse pipeline."""

    intent: TelegramIntent
    confidence: float = Field(..., ge=0.0, le=1.0)
    target_company: Optional[str] = None
    target_title: Optional[str] = None
    job_data: Optional[JobUpsertPayload] = Field(
        None, description="Populated when intent is add_job"
    )
    note_data: Optional[NotePayload] = Field(
        None, description="Populated when intent is add_note"
    )
    update_data: Optional[JobUpdatePayload] = Field(
        None, description="Populated when intent is update_job"
    )
    query_text: Optional[str] = Field(
        None, description="Rephrased query when intent is query or list_jobs"
    )


class EmailParseResult(BaseModel):
    """Result of parsing a job-related email."""

    intent: Literal[
        "new_application",
        "status_update",
        "interview_invite",
        "offer",
        "rejection",
        "unrelated",
    ]
    company: Optional[str] = Field(None, description="Company name from email")
    title: Optional[str] = Field(None, description="Role title from email")
    status: Optional[JobStatus] = Field(None, description="New status if status update")
    interview_date: Optional[str] = Field(
        None, description="Interview date/time if present"
    )
    notes: Optional[str] = Field(None, description="Key info from email")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score 0-1")
```

**Step 3: Verify ai_schemas imports work**

Run: `python -c "from jobs.ai_schemas import TelegramIntent, IntentClassification, NotePayload, JobUpdatePayload, TelegramParseResult; print('OK')"`
Expected: OK

**Step 4: Commit**

```bash
git add jobs/ai_schemas.py
git commit -m "feat: add ADD_NOTE/LIST_JOBS intents, confidence scoring, new payloads"
```

---

### Task 2: Rewrite telegram_ai.py — 3-stage pipeline with conversation context

**Files:**
- Modify: `jobs/telegram_ai.py:1-72`

**Step 1: Write failing test**

Run: `python -m pytest tests/test_ai_parsing.py::TestTelegramAIParsing -v`
Expected: Tests pass (existing tests use old schema, will fail on new imports)

**Step 2: Rewrite telegram_ai.py**

Replace `jobs/telegram_ai.py` with:

```python
import logging
import re
from typing import Optional
from .ai_schemas import (
    IntentClassification,
    JobUpsertPayload,
    NotePayload,
    JobUpdatePayload,
    TelegramIntent,
    TelegramParseResult,
)

logger = logging.getLogger(__name__)

URL_PATTERN = re.compile(r"https?://\S+")
CONFIDENCE_THRESHOLD = 0.5

# In-memory conversation context: chat_id -> list of (role, content)
_chat_history: dict[str, list[tuple[str, str]]] = {}
MAX_HISTORY = 5


def _add_to_history(chat_id: str, role: str, content: str):
    """Add a message to conversation history."""
    if chat_id not in _chat_history:
        _chat_history[chat_id] = []
    _chat_history[chat_id].append((role, content))
    if len(_chat_history[chat_id]) > MAX_HISTORY:
        _chat_history[chat_id] = _chat_history[chat_id][-MAX_HISTORY:]


def _get_context(chat_id: str) -> str:
    """Get formatted conversation context for a chat."""
    if chat_id not in _chat_history or not _chat_history[chat_id]:
        return ""
    lines = ["Recent conversation:"]
    for role, content in _chat_history[chat_id]:
        lines.append(f"{role}: {content[:200]}")
    return "\n".join(lines)


def _fetch_url_text(url: str) -> Optional[str]:
    """Fetch a job posting URL and return clean text."""
    try:
        import trafilatura
        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            text = trafilatura.extract(downloaded, include_links=False, include_images=False)
            return text[:4000] if text else None
    except Exception as e:
        logger.warning(f"URL fetch failed for {url}: {e}")
    return None


INTENT_SYSTEM = """You are a job tracker assistant. Classify the user's intent.

Intents:
- add_job: User is REPORTING a NEW job application they submitted or found.
  Examples: "Applied to SRE at Google", "Just sent my resume to Stripe",
  pasting a job URL, forwarding application details.

- add_note: User wants to ADD A NOTE or COMMENT to an EXISTING job application.
  Examples: "Add note on Google SRE: had phone screen today",
  "Note for Stripe: recruiter said 2 weeks", "Update notes on my Amazon app".
  Key signal: references an EXISTING job + provides commentary/info to save.

- update_job: User wants to CHANGE THE STATUS of an existing application.
  Examples: "Got rejected from Google", "Interview at Stripe next week",
  "Received offer from Amazon", "They ghosted me".
  Key signal: implies a status transition (applied→interview, etc).

- query: User is ASKING A QUESTION about their applications.
  Examples: "What's my Google status?", "How many rejections this month?",
  "Which companies am I waiting on?"

- list_jobs: User wants to SEE or LIST their applications.
  Examples: "Show all my applications", "List interview stage jobs",
  "What did I apply to this week?"

- unknown: Cannot determine intent clearly.

CRITICAL DISTINCTIONS:
- "Add note" / "Note for" / "Note on" → add_note (NOT add_job)
- "Applied to X" / "Just applied" → add_job
- "Got rejected" / "Got an offer" → update_job
- If user mentions an existing company + provides info to record → add_note
- If user describes submitting a NEW application → add_job

Also extract the target company name and job title if mentioned."""


def classify_intent(
    message_text: str, instructor_client, model: str, chat_id: str = ""
) -> IntentClassification:
    """Stage 1: Classify user intent with confidence scoring."""
    context = message_text
    history_context = _get_context(chat_id)
    if history_context:
        context = f"{history_context}\n\nCurrent message: {message_text}"

    url_match = URL_PATTERN.search(message_text)
    if url_match:
        url = url_match.group(0)
        page_text = _fetch_url_text(url)
        if page_text:
            context = (
                f"The user sent this URL: {url}\n\n"
                f"Page content:\n{page_text}\n\n"
                f"User's message: {message_text}"
            )

    result = instructor_client.chat.completions.create(
        model=model,
        response_model=IntentClassification,
        messages=[
            {"role": "system", "content": INTENT_SYSTEM},
            {"role": "user", "content": context},
        ],
        temperature=0.1,
        max_retries=2,
    )
    logger.info(
        "telegram.ai.stage1_classify intent=%s confidence=%.2f reasoning=%s "
        "company=%s title=%s",
        result.intent.value, result.confidence, result.reasoning,
        result.target_company, result.target_title,
    )
    return result


ADD_JOB_SYSTEM = """You are a job tracker data extractor.
The user is reporting a new job application. Extract structured job data.
Be precise with company names and job titles. If not explicitly stated,
use reasonable defaults (status=applied, source=telegram)."""

ADD_NOTE_SYSTEM = """You are a job tracker data extractor.
The user wants to add a note to an existing job application.
Extract ONLY the note content — the actual information they want to save.
Do NOT include the job title or company in the note text itself."""

UPDATE_JOB_SYSTEM = """You are a job tracker data extractor.
The user is reporting a status change on an existing job application.
Determine the new status and any additional notes.
Valid statuses: saved, applied, assessment, interview, offer, rejected, ghosted, archived."""

QUERY_SYSTEM = """You are a job tracker query parser.
Rephrase the user's question as a clear, specific query about their job applications."""


def extract_job_data(message_text: str, instructor_client, model: str) -> JobUpsertPayload:
    """Stage 3 for ADD_JOB: Extract structured job data."""
    context = message_text
    url_match = URL_PATTERN.search(message_text)
    if url_match:
        page_text = _fetch_url_text(url_match.group(0))
        if page_text:
            context = f"URL: {url_match.group(0)}\nPage content:\n{page_text}\n\nUser's message: {message_text}"

    return instructor_client.chat.completions.create(
        model=model,
        response_model=JobUpsertPayload,
        messages=[
            {"role": "system", "content": ADD_JOB_SYSTEM},
            {"role": "user", "content": context},
        ],
        temperature=0.3,
        max_retries=2,
    )


def extract_note_data(message_text: str, instructor_client, model: str) -> NotePayload:
    """Stage 3 for ADD_NOTE: Extract note content."""
    return instructor_client.chat.completions.create(
        model=model,
        response_model=NotePayload,
        messages=[
            {"role": "system", "content": ADD_NOTE_SYSTEM},
            {"role": "user", "content": message_text},
        ],
        temperature=0.3,
        max_retries=2,
    )


def extract_update_data(message_text: str, instructor_client, model: str) -> JobUpdatePayload:
    """Stage 3 for UPDATE_JOB: Extract status change data."""
    return instructor_client.chat.completions.create(
        model=model,
        response_model=JobUpdatePayload,
        messages=[
            {"role": "system", "content": UPDATE_JOB_SYSTEM},
            {"role": "user", "content": message_text},
        ],
        temperature=0.3,
        max_retries=2,
    )


def extract_query_text(message_text: str, instructor_client, model: str) -> str:
    """Stage 3 for QUERY/LIST_JOBS: Rephrase as structured query."""
    class QueryRephrase(BaseModel):
        rephrased: str

    result = instructor_client.chat.completions.create(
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


def ai_parse_telegram_message(
    message_text: str, instructor_client, model: str, chat_id: str = ""
) -> TelegramParseResult:
    """
    Multi-stage Telegram message parser.
    Stage 1: Classify intent (low temperature, confidence scoring)
    Stage 2: Job matching (deterministic — handled by caller)
    Stage 3: Data extraction (intent-specific schema + prompt)
    """
    # Add to history
    if chat_id:
        _add_to_history(chat_id, "user", message_text)

    # Stage 1: Classify
    classification = classify_intent(message_text, instructor_client, model, chat_id)

    # Confidence gate
    if classification.confidence < CONFIDENCE_THRESHOLD:
        logger.warning(
            "telegram.ai.low_confidence intent=%s confidence=%.2f",
            classification.intent.value, classification.confidence,
        )
        return TelegramParseResult(
            intent=TelegramIntent.UNKNOWN,
            confidence=classification.confidence,
        )

    intent = classification.intent

    # Stage 3: Extract data based on intent
    try:
        if intent == TelegramIntent.ADD_JOB:
            job_data = extract_job_data(message_text, instructor_client, model)
            logger.info("telegram.ai.stage3_extract_job title=%s company=%s",
                        job_data.title, job_data.company)
            return TelegramParseResult(
                intent=intent, confidence=classification.confidence,
                target_company=classification.target_company,
                target_title=classification.target_title,
                job_data=job_data,
            )

        elif intent == TelegramIntent.ADD_NOTE:
            note_data = extract_note_data(message_text, instructor_client, model)
            logger.info("telegram.ai.stage3_extract_note text=%s", note_data.note_text[:100])
            return TelegramParseResult(
                intent=intent, confidence=classification.confidence,
                target_company=classification.target_company,
                target_title=classification.target_title,
                note_data=note_data,
            )

        elif intent == TelegramIntent.UPDATE_JOB:
            update_data = extract_update_data(message_text, instructor_client, model)
            logger.info("telegram.ai.stage3_extract_update status=%s", update_data.new_status)
            return TelegramParseResult(
                intent=intent, confidence=classification.confidence,
                target_company=classification.target_company,
                target_title=classification.target_title,
                update_data=update_data,
            )

        elif intent in (TelegramIntent.QUERY, TelegramIntent.LIST_JOBS):
            query_text = extract_query_text(message_text, instructor_client, model)
            logger.info("telegram.ai.stage3_extract_query text=%s", query_text[:100])
            return TelegramParseResult(
                intent=intent, confidence=classification.confidence,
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
            intent=TelegramIntent.UNKNOWN, confidence=0.0,
        )
```

**Step 3: Verify imports**

Run: `python -c "from jobs.telegram_ai import ai_parse_telegram_message, classify_intent; print('OK')"`
Expected: OK

**Step 4: Commit**

```bash
git add jobs/telegram_ai.py
git commit -m "feat: rewrite as 3-stage pipeline with confidence gating and conversation context"
```

---

### Task 3: Update services.py — Add fuzzy match and centralized helpers

**Files:**
- Modify: `jobs/services.py:1-107`

**Step 1: Add new functions to services.py**

Edit `jobs/services.py` — Add at end of file (after line 107):

```python
def find_job_fuzzy(user, company: str, title: Optional[str] = None):
    """
    Fuzzy-match a job by company (and optionally title) for a user.
    Uses rapidfuzz for matching. Returns Job instance or None.
    """
    from rapidfuzz import fuzz, process

    existing_jobs = list(Job.objects.filter(user=user).values("id", "company", "title"))
    if not existing_jobs:
        return None

    company_choices = {str(j["id"]): j["company"] for j in existing_jobs}
    match = process.extractOne(
        company, company_choices, scorer=fuzz.token_sort_ratio, score_cutoff=75
    )
    if not match:
        logger.warning("find_job_fuzzy.no_match company=%s", company)
        return None

    matched_id = match[2]

    if title:
        company_name = company_choices[matched_id]
        candidates = [j for j in existing_jobs if j["company"] == company_name]
        if len(candidates) > 1:
            title_choices = {str(j["id"]): j["title"] for j in candidates}
            title_match = process.extractOne(
                title, title_choices, scorer=fuzz.token_sort_ratio, score_cutoff=60
            )
            if title_match:
                matched_id = title_match[2]

    logger.info("find_job_fuzzy.matched id=%s company=%s title=%s", matched_id, company, title)
    return Job.objects.get(id=matched_id)


def add_note_to_job(job, note_text, activity_type=ActivityType.TELEGRAM, prefix=""):
    """Add a note (Activity with type=NOTE) to an existing job."""
    Activity.objects.create(
        job=job,
        type=ActivityType.NOTE,
        description=f"{prefix}{note_text}",
    )
    logger.info("add_note.created job_id=%s note_length=%d", job.id, len(note_text))
    return job


def update_job_status(job, new_status=None, notes=None,
                      activity_type=ActivityType.TELEGRAM, prefix=""):
    """Update a job's status and/or append notes. Handles applied_at logic."""
    changed = False
    old_status = job.status

    if new_status and new_status != old_status:
        job.status = new_status
        if new_status == "applied" and not job.applied_at:
            job.applied_at = timezone.now()
            logger.info("update_job_status.set_applied_at job_id=%s", job.id)
        changed = True

    if notes:
        job.notes = (job.notes or "") + f"\n{notes}"
        changed = True

    if changed:
        job.save()
        activity_type_map = {
            "applied": ActivityType.STATUS_CHANGE,
            "assessment": ActivityType.STATUS_CHANGE,
            "interview": ActivityType.STATUS_CHANGE,
            "offer": ActivityType.STATUS_CHANGE,
            "rejected": ActivityType.STATUS_CHANGE,
            "ghosted": ActivityType.STATUS_CHANGE,
            "archived": ActivityType.STATUS_CHANGE,
        }
        activity = activity_type_map.get(new_status, activity_type)
        desc_parts = []
        if new_status and new_status != old_status:
            desc_parts.append(f"status changed from {old_status} to {new_status}")
        if notes:
            desc_parts.append(f"notes updated")
        Activity.objects.create(
            job=job,
            type=activity,
            description=f"{prefix}{'; '.join(desc_parts)}",
        )
        logger.info("update_job_status.updated job_id=%s status=%s->%s notes=%s",
                    job.id, old_status, job.status, bool(notes))

    return job
```

**Step 2: Verify imports**

Run: `python -c "from jobs.services import find_job_fuzzy, add_note_to_job, update_job_status; print('OK')"`
Expected: OK

**Step 3: Commit**

```bash
git add jobs/services.py
git commit -m "feat: add find_job_fuzzy, add_note_to_job, update_job_status helpers"
```

---

### Task 4: Update telegram_views.py — Dispatch on new intents

**Files:**
- Modify: `jobs/telegram_views.py:68-177`

**Step 1: Replace _route_freeform_message**

Edit `jobs/telegram_views.py` — Replace function `_route_freeform_message` (lines 68-177):

```python
def _route_freeform_message(text: str, user, chat_id: str) -> str:
    """Route non-slash-command messages through multi-stage AI pipeline."""
    from django.conf import settings
    from jobs.services import find_job_fuzzy, add_note_to_job, update_job_status
    from jobs.ai_schemas import TelegramIntent

    logger.info("telegram.ai.parse_start text=%s user=%s", text[:100], user.email)

    if not getattr(settings, "AI_ENABLED", False) or not settings.AI_API_KEY:
        logger.warning("telegram.ai_disabled")
        return "🤖 AI not configured. Send /help for usage."

    try:
        client = get_default_client()
        model = getattr(settings, "AI_MODEL", "gpt-4o-mini")
    except Exception as e:
        logger.error("telegram.ai.client_init_failed error=%s", e)
        return f"⚠️ AI unavailable: {e}"

    try:
        result = ai_parse_telegram_message(text, client, model, chat_id=chat_id)
        logger.info(
            "telegram.ai.parsed intent=%s confidence=%.2f",
            result.intent.value, result.confidence,
        )
    except Exception as e:
        logger.error("telegram.ai.parse_failed error=%s", e)
        return f"⚠️ AI parsing failed: {e}"

    # ADD_JOB
    if result.intent == TelegramIntent.ADD_JOB and result.job_data:
        payload = result.job_data
        job, created = upsert_job(
            {
                "title": payload.title,
                "company": payload.company,
                "source": payload.source or "telegram",
                "status": payload.status.value,
                "source_url": payload.url,
                "location": payload.location,
                "salary_range": payload.salary,
                "notes": payload.notes,
            },
            user=user,
            activity_type=ActivityType.TELEGRAM,
            activity_prefix="Telegram AI: ",
        )
        if job:
            action = "Added" if created else "Updated"
            return f"✅ {action}: {job.title} @ {job.company}\nStatus: `{job.status}` | Source: `{job.source}`"
        return "⚠️ Could not add job. Title and company required."

    # ADD_NOTE
    elif result.intent == TelegramIntent.ADD_NOTE and result.note_data:
        target_company = result.target_company or text
        target_title = result.target_title
        job = find_job_fuzzy(user, company=target_company, title=target_title)
        if not job:
            return (
                "⚠️ Could not find a matching job application. "
                "Please check the company name and try again."
            )
        note_text = result.note_data.note_text
        add_note_to_job(job, note_text, activity_type=ActivityType.TELEGRAM, prefix="Telegram AI: ")
        return f"📝 Note added to *{job.title} @ {job.company}*:\n_{note_text[:200]}_"

    # UPDATE_JOB
    elif result.intent == TelegramIntent.UPDATE_JOB and result.update_data:
        payload = result.update_data
        target_company = result.target_company or text
        target_title = result.target_title
        job = find_job_fuzzy(user, company=target_company, title=target_title)
        if not job:
            return "⚠️ Could not find a matching job application to update."

        new_status = payload.new_status.value if payload.new_status else None
        update_job_status(
            job,
            new_status=new_status,
            notes=payload.note_text,
            activity_type=ActivityType.TELEGRAM,
            prefix="Telegram AI: ",
        )
        parts = [f"✅ Updated *{job.title} @ {job.company}*"]
        if new_status:
            parts.append(f"Status → `{job.status}`")
        if payload.note_text:
            parts.append(f"Note: _{payload.note_text[:100]}_")
        return "\n".join(parts)

    # QUERY / LIST_JOBS
    elif result.intent in (TelegramIntent.QUERY, TelegramIntent.LIST_JOBS) and result.query_text:
        logger.info("telegram.ai.query text=%s", result.query_text[:100])
        return handle_nlp_query(result.query_text, user, client, model)

    # UNKNOWN
    else:
        logger.warning("telegram.ai.unknown_intent text=%s", text[:100])
        return (
            "🤖 I couldn't understand that. Try:\n"
            "• Paste a job URL\n"
            "• 'Applied to Backend Engineer at Stripe'\n"
            "• 'Add note on Google SRE: had phone screen'\n"
            "• 'What's my Google application status?'"
        )
```

**Step 2: Update function call to pass chat_id**

Find where `ai_parse_telegram_message` is called (line 94) and add `chat_id=chat_id`:

```python
result = ai_parse_telegram_message(text, client, model, chat_id=chat_id)
```

**Step 3: Verify**

Run: `python -c "from jobs.telegram_views import _route_freeform_message; print('OK')"`
Expected: OK

**Step 4: Commit**

```bash
git add jobs/telegram_views.py
git commit -m "feat: dispatch on new intents, use centralized helpers"
```

---

### Task 5: Update process_emails.py — Use centralized update_job_status

**Files:**
- Modify: `jobs/management/commands/process_emails.py:127-188`

**Step 1: Replace direct status update block**

In `process_emails.py`, find lines 141-178 (the direct status update code). Replace with:

```python
from jobs.services import update_job_status

if job:
    intent_to_status = {
        "interview_invite": "interview",
        "offer": "offer",
        "rejection": "rejected",
        "status_update": ai_result.status.value if ai_result.status else None,
    }
    new_status = intent_to_status.get(ai_result.intent)

    notes_parts = []
    if ai_result.interview_date:
        notes_parts.append(f"Interview: {ai_result.interview_date}")
    if ai_result.notes:
        notes_parts.append(ai_result.notes)
    notes = " | ".join(notes_parts) if notes_parts else None

    update_job_status(
        job,
        new_status=new_status,
        notes=notes,
        activity_type=ActivityType.EMAIL,
        prefix="Email AI: ",
    )
    self.stdout.write(f"  [AI] Updated {job.company} → {new_status}")
```

**Step 2: Verify**

Run: `python -c "from jobs.management.commands.process_emails import Command; print('OK')"`
Expected: OK

**Step 3: Commit**

```bash
git add jobs/management/commands/process_emails.py
git commit -m "feat: use centralized update_job_status for email status updates"
```

---

### Task 6: Update llm_client.py — Add timeout

**Files:**
- Modify: `jobs/llm_client.py:32`

**Step 1: Add timeout to OpenAI client**

Edit `jobs/llm_client.py` line 32 — change:
```python
raw_client = openai.OpenAI(api_key=api_key, base_url=base_url)
```
to:
```python
raw_client = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=30.0)
```

**Step 2: Verify**

Run: `python -c "from jobs.llm_client import get_instructor_client; c = get_instructor_client('openai', 'sk-test'); print('OK')"`
Expected: OK

**Step 3: Commit**

```bash
git add jobs/llm_client.py
git commit -m "fix: add 30s timeout to LLM client"
```

---

### Task 7: Update tests — Add new test cases

**Files:**
- Modify: `tests/test_ai_parsing.py`
- Modify: `tests/test_telegram.py`

**Step 1: Add intent classification tests to test_ai_parsing.py**

Edit `tests/test_ai_parsing.py` — Add new test class after existing tests:

```python
class TestIntentClassification:
    """Tests for Stage 1 intent classification."""

    def test_add_note_classified_correctly(self):
        """'Add note on X' must NOT become add_job."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = IntentClassification(
            intent=TelegramIntent.ADD_NOTE,
            confidence=0.92,
            reasoning="User says 'add note on', referencing existing job",
            target_company="Foobar GmbH",
            target_title="Python Django Developer",
        )
        from jobs.telegram_ai import classify_intent
        result = classify_intent(
            "Add one note on PYTHON DJANGO DEVELOPER @ FOOBAR GMBH",
            mock_client, "gpt-4o-mini", ""
        )
        assert result.intent == TelegramIntent.ADD_NOTE
        assert result.confidence > 0.8

    def test_add_job_classified_correctly(self):
        """'Applied to X' must be add_job."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = IntentClassification(
            intent=TelegramIntent.ADD_JOB,
            confidence=0.95,
            reasoning="User reporting a new application",
            target_company="Google",
            target_title="SRE",
        )
        from jobs.telegram_ai import classify_intent
        result = classify_intent(
            "Just applied to SRE at Google", mock_client, "gpt-4o-mini", ""
        )
        assert result.intent == TelegramIntent.ADD_JOB

    def test_low_confidence_returns_unknown(self):
        """Low confidence should return UNKNOWN."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = IntentClassification(
            intent=TelegramIntent.ADD_JOB,
            confidence=0.3,
            reasoning="Unclear message",
            target_company=None,
            target_title=None,
        )
        from jobs.telegram_ai import ai_parse_telegram_message
        result = ai_parse_telegram_message(
            "something ambiguous", mock_client, "gpt-4o-mini", ""
        )
        assert result.intent == TelegramIntent.UNKNOWN


class TestFuzzyJobMatch:
    """Tests for find_job_fuzzy in services."""

    @pytest.fixture(autouse=True)
    def setup_db(self, db):
        from django.contrib.auth.models import User
        from jobs.models import Source, Job
        self.user = User.objects.create_user("test", password="test")
        source = Source.objects.create(name="linkedin")
        Job.objects.create(
            user=self.user, title="Python Django Developer",
            company="Foobar GmbH", source=source, status="applied",
        )
        Job.objects.create(
            user=self.user, title="SRE", company="Google",
            source=source, status="applied",
        )

    def test_exact_match(self):
        from jobs.services import find_job_fuzzy
        job = find_job_fuzzy(self.user, "Foobar GmbH")
        assert job is not None
        assert job.company == "Foobar GmbH"

    def test_fuzzy_match(self):
        from jobs.services import find_job_fuzzy
        job = find_job_fuzzy(self.user, "Foobar gmbh")
        assert job is not None

    def test_no_match(self):
        from jobs.services import find_job_fuzzy
        job = find_job_fuzzy(self.user, "Nonexistent Corp")
        assert job is None
```

**Step 2: Add integration test to test_telegram.py**

Add test for ADD_NOTE not creating a new job (requires reading test_telegram.py structure first):

```python
def test_freeform_add_note_does_not_create_job(self):
    """ADD_NOTE intent must add a note, NOT create a new job."""
    # See implementation in test file after reading structure
```

**Step 3: Run tests**

Run: `python -m pytest tests/test_ai_parsing.py -v`
Expected: All tests pass

**Step 4: Commit**

```bash
git add tests/test_ai_parsing.py tests/test_telegram.py
git commit -m "test: add intent classification and fuzzy match tests"
```

---

### Task 8: Final verification

**Step 1: Run all tests**

Run: `python -m pytest tests/ -v --tb=short 2>&1 | tail -40`
Expected: All pass

**Step 2: Check Django config**

Run: `python manage.py check`
Expected: No errors

**Step 3: Commit all remaining changes**

```bash
git status
git add -A
git commit -m "fix: complete AI layer implementation"
```

---

## Execution Choice

**Plan complete and saved to `docs/plans/2026-04-07-ai-layer-fix-design.md`. Two execution options:**

**1. Subagent-Driven (this session)** - I dispatch fresh subagent per task, review between tasks, fast iteration

**2. Parallel Session (separate)** - Open new session with executing-plans, batch execution with checkpoints

**Which approach?**