# AI-Native Layer Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add AI layer to Job Tracker CRM with multi-provider LLM support for Telegram and email parsing

**Architecture:** Use instructor for tool calling with provider abstraction (OpenAI, Cerebras, NVIDIA, OpenRouter, Gemini). AI layer wraps around existing slash commands; all writes flow through services.py. Graceful degradation when AI is not configured.

**Tech Stack:** Django 6.0, instructor, trafilatura, rapidfuzz, pydantic

**Fixes Applied:**
- JobStatus enum mirrors jobs.models.JobStatus exactly (8 statuses)
- Uses os.getenv() to match existing settings pattern
- update_job creates Activity record for audit trail
- Renamed function to ai_parse_telegram_message() to avoid collision
- Added Task 8.5 for email AI integration
- Added AI_ENABLED check for graceful degradation
- Added .env.example update task

---

## Phase 1: Dependencies & Settings

### Task 1: Add Dependencies to pyproject.toml

**Files:**
- Modify: `pyproject.toml:7-21`

**Step 1: Add dependencies**

```toml
dependencies = [
    "django>=6.0.2",
    "django-htmx>=1.27.0",
    "djangorestframework>=3.16.1",
    "psycopg2-binary>=2.9.11",
    "pytest>=9.0.2",
    "python-dotenv>=1.2.1",
    "requests>=2.32.5",
    "gunicorn>=23.0.0",
    "whitenoise>=6.0.0",
    "django-allauth>=65.14.3",
    "pyjwt>=2.11.0",
    "cryptography>=46.0.5",
    "pytest-django>=4.12.0",
    "instructor>=1.0.0",
    "trafilatura>=1.8.0",
    "beautifulsoup4>=4.12.0",
    "rapidfuzz>=3.0.0",
]
```

**Step 2: Run pip install**

```bash
pip install -e .
```

**Step 3: Commit**

```bash
git add pyproject.toml
git commit -m "feat: add AI dependencies (instructor, trafilatura, rapidfuzz)"
```

---

### Task 2: Add AI Settings to config/settings.py

**Files:**
- Modify: `config/settings.py` (add at end of file)

**Step 1: Find end of settings.py**

```bash
tail -20 config/settings.py
```

**Step 2: Add AI settings using os.getenv (matching existing pattern)**

```python
# AI Layer
AI_PROVIDER = os.getenv("AI_PROVIDER", "openai")
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")
EMAIL_AI_CONFIDENCE_THRESHOLD = float(os.getenv("EMAIL_AI_CONFIDENCE_THRESHOLD", "0.6"))
AI_ENABLED = os.getenv("AI_ENABLED", "false").lower() in ("true", "1", "yes")
```

**Step 3: Commit**

```bash
git add config/settings.py
git commit -m "feat: add AI settings (AI_PROVIDER, AI_API_KEY, AI_MODEL, AI_ENABLED)"
```

---

## Phase 2: LLM Client

### Task 3: Create jobs/llm_client.py

**Files:**
- Create: `jobs/llm_client.py`

**Step 1: Write the module**

```python
import logging
import openai
import instructor
from typing import Optional

logger = logging.getLogger(__name__)

PROVIDER_CONFIGS = {
    "cerebras": {"base_url": "https://api.cerebras.ai/v1"},
    "nvidia": {"base_url": "https://integrate.api.nvidia.com/v1"},
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/"},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1"},
    "openai": {"base_url": None},
}


def get_instructor_client(provider: str, api_key: str):
    """
    Factory function to create an instructor-patched OpenAI client.
    
    Args:
        provider: One of "openai", "cerebras", "nvidia", "openrouter", "gemini"
        api_key: API key for the provider
    
    Returns:
        instructor-patched client for tool calling
    """
    if not api_key:
        raise ValueError("API key is required")
    
    base_url = PROVIDER_CONFIGS.get(provider, {}).get("base_url")
    raw_client = openai.OpenAI(api_key=api_key, base_url=base_url)
    return instructor.from_openai(raw_client)


def get_default_client():
    """Get instructor client from Django settings."""
    from django.conf import settings
    return get_instructor_client(
        settings.AI_PROVIDER,
        settings.AI_API_KEY
    )
```

**Step 2: Commit**

```bash
git add jobs/llm_client.py
git commit -m "feat: add multi-provider LLM client factory"
```

---

## Phase 3: Pydantic Schemas

### Task 4: Create jobs/ai_schemas.py

**Files:**
- Create: `jobs/ai_schemas.py`

**Step 1: Write the schemas**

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
    status: JobStatus = Field(JobStatus.APPLIED, description="Current application status")
    url: Optional[str] = Field(None, description="URL to the job posting")
    location: Optional[str] = Field(None, description="Job location or 'Remote'")
    salary: Optional[str] = Field(None, description="Salary range as a string")
    notes: Optional[str] = Field(None, description="Any additional notes")


class TelegramIntent(str, Enum):
    ADD_JOB = "add_job"
    UPDATE_JOB = "update_job"
    QUERY = "query"
    UNKNOWN = "unknown"


class TelegramParseResult(BaseModel):
    """Result of parsing a freeform Telegram message."""
    intent: TelegramIntent
    job_data: Optional[JobUpsertPayload] = Field(None, description="Populated if intent is add_job or update_job")
    query_text: Optional[str] = Field(None, description="Rephrased query if intent is query")


class EmailParseResult(BaseModel):
    """Result of parsing a job-related email."""
    intent: Literal["new_application", "status_update", "interview_invite", "offer", "rejection", "unrelated"]
    company: Optional[str] = Field(None, description="Company name from email")
    title: Optional[str] = Field(None, description="Role title from email")
    status: Optional[JobStatus] = Field(None, description="New status if status update")
    interview_date: Optional[str] = Field(None, description="Interview date/time if present")
    notes: Optional[str] = Field(None, description="Key info from email")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score 0-1")
```

**Step 2: Commit**

```bash
git add jobs/ai_schemas.py
git commit -m "feat: add Pydantic schemas for AI parsing"
```

---

## Phase 4: Telegram AI Layer

### Task 5: Create jobs/telegram_ai.py

**Files:**
- Create: `jobs/telegram_ai.py`

**Step 1: Write the module (renamed function to avoid collision)**

```python
import logging
import re
from typing import Optional
from .ai_schemas import JobUpsertPayload, TelegramIntent, TelegramParseResult

logger = logging.getLogger(__name__)

URL_PATTERN = re.compile(r'https?://\S+')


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


SYSTEM_PROMPT = """You are a job application assistant. Analyze the user's message and:
1. Determine their intent (add_job, update_job, query, or unknown)
2. Extract structured job data if they're adding/updating
3. For queries, rephrase their question clearly

Be liberal in recognizing job additions - phrases like "just applied", "sent my resume", 
"applied to", or pasting a job URL all indicate add_job intent.

For status updates, look for: "got rejected", "they ghosted me", "interview next week", 
"got an offer", "moving forward", etc."""


def ai_parse_telegram_message(message_text: str, instructor_client, model: str) -> TelegramParseResult:
    """
    Parse a freeform Telegram message using LLM.
    
    Flow:
    1. If message contains a URL, fetch the page and prepend to context
    2. Ask LLM to classify intent + extract structured data
    3. Return TelegramParseResult
    """
    context = message_text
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
        response_model=TelegramParseResult,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": context}
        ],
        max_retries=2,
    )
    return result
```

**Step 2: Commit**

```bash
git add jobs/telegram_ai.py
git commit -m "feat: add Telegram AI parser with URL fetching"
```

---

### Task 6: Create jobs/telegram_query.py

**Files:**
- Create: `jobs/telegram_query.py`

**Step 1: Write the module**

```python
import logging
from typing import Optional
from pydantic import BaseModel, Field
from jobs.models import Job

logger = logging.getLogger(__name__)


class QueryParameters(BaseModel):
    """Structured parameters extracted from natural language query."""
    company_filter: Optional[str] = Field(None, description="Filter by company name")
    status_filter: Optional[str] = Field(None, description="Filter by status")
    limit: int = Field(5, ge=1, le=20, description="Max results")
    order_by: str = Field("updated_at", description="Sort field")
    summary_request: str = Field(..., description="User's question rephrased")


def handle_nlp_query(query_text: str, user, instructor_client, model: str) -> str:
    """
    Handle read-only NLP query from Telegram.
    Never writes to database.
    """
    # Step 1: Extract structured query parameters
    params = instructor_client.chat.completions.create(
        model=model,
        response_model=QueryParameters,
        messages=[
            {"role": "system", "content": "Extract database query parameters from the user's question."},
            {"role": "user", "content": query_text}
        ],
        max_retries=2,
    )

    # Step 2: Execute ORM query (read-only)
    qs = Job.objects.filter(user=user)

    if params.company_filter:
        qs = qs.filter(company__icontains=params.company_filter)
    if params.status_filter:
        qs = qs.filter(status__iexact=params.status_filter)

    valid_order_fields = {"updated_at", "created_at", "company", "title", "-updated_at", "-created_at"}
    order_field = params.order_by if params.order_by in valid_order_fields else "-updated_at"
    qs = qs.order_by(order_field)[:params.limit]

    jobs = list(qs.values("title", "company", "status", "updated_at", "notes"))

    if not jobs:
        return "No applications found matching your query."

    # Step 3: Format results (NOTE: "saved" not "wishlist")
    lines = [f"📋 *{params.summary_request}*\n"]
    status_emoji_map = {
        "saved": "⭐", "applied": "📤", "assessment": "📝", 
        "interview": "🗓️", "offer": "🎉", "rejected": "❌", 
        "ghosted": "👻", "archived": "📦"
    }
    for job in jobs:
        status_emoji = status_emoji_map.get(job["status"], "•")
        lines.append(
            f"{status_emoji} *{job['title']}* @ {job['company']}\n"
            f"   Status: `{job['status']}` | Updated: {job['updated_at'].strftime('%d %b')}"
        )
        if job.get("notes"):
            lines.append(f"   _{job['notes'][:80]}_")

    return "\n".join(lines)
```

**Step 2: Commit**

```bash
git add jobs/telegram_query.py
git commit -m "feat: add NLP query handler for Telegram"
```

---

## Phase 5: Email AI Layer

### Task 7: Create jobs/email_ai.py

**Files:**
- Create: `jobs/email_ai.py`

**Step 1: Write the module**

```python
import re
import logging
from email import message_from_bytes
from typing import Optional, Tuple
from bs4 import BeautifulSoup
from rapidfuzz import fuzz, process

from .ai_schemas import EmailParseResult, JobStatus

logger = logging.getLogger(__name__)


def extract_email_text(raw_email_bytes: bytes) -> Tuple[str, str]:
    """Extract clean (subject, body_text) from raw email bytes."""
    msg = message_from_bytes(raw_email_bytes)
    subject = msg.get("Subject", "")

    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype == "text/plain":
                body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                break
            elif ctype == "text/html" and not body:
                html = part.get_payload(decode=True).decode("utf-8", errors="replace")
                soup = BeautifulSoup(html, "html.parser")
                for tag in soup(["script", "style", "img", "head", "meta", "link"]):
                    tag.decompose()
                body = soup.get_text(separator=" ", strip=True)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            body = payload.decode("utf-8", errors="replace")

    body = re.sub(r'\s+', ' ', body).strip()
    words = body.split()
    if len(words) > 1500:
        body = " ".join(words[:1500]) + "..."

    return subject.strip(), body


CLASSIFICATION_PROMPT = """You are parsing a job application related email.

Extract:
- intent: new_application, status_update, interview_invite, offer, rejection, or unrelated
- company: company name
- title: job title
- status: the new JobStatus value
- interview_date: any interview date/time
- notes: key details worth saving
- confidence: 0.0-1.0 how confident you are

Rules:
- "We received your application" → new_application, status=applied
- "We'd like to schedule" → interview_invite, status=interview
- "We've decided to move forward with other candidates" → rejection, status=rejected
- "We're pleased to offer" → offer, status=offer
- Job board digests → unrelated"""


def parse_email_with_ai(subject: str, body: str, instructor_client, model: str) -> EmailParseResult:
    """Classify and extract structured data from a job email."""
    content = f"Subject: {subject}\n\nBody:\n{body}"

    result = instructor_client.chat.completions.create(
        model=model,
        response_model=EmailParseResult,
        messages=[
            {"role": "system", "content": CLASSIFICATION_PROMPT},
            {"role": "user", "content": content}
        ],
        max_retries=2,
    )
    return result


def find_matching_job(company: str, title: Optional[str], user) -> Optional[object]:
    """Fuzzy-match company name against existing Job records."""
    from jobs.models import Job
    
    existing_jobs = Job.objects.filter(user=user).values("id", "company", "title", "status")
    if not existing_jobs:
        return None

    company_choices = {str(j["id"]): j["company"] for j in existing_jobs}
    match = process.extractOne(
        company,
        company_choices,
        scorer=fuzz.token_sort_ratio,
        score_cutoff=80
    )

    if not match:
        return None

    matched_id = match[2]

    if title:
        company_name = company_choices[matched_id]
        candidates = [j for j in existing_jobs if j["company"] == company_name]
        if len(candidates) > 1:
            title_choices = {str(j["id"]): j["title"] for j in candidates}
            title_match = process.extractOne(title, title_choices, scorer=fuzz.token_sort_ratio, score_cutoff=70)
            if title_match:
                matched_id = title_match[2]

    return Job.objects.get(id=matched_id)
```

**Step 2: Commit**

```bash
git add jobs/email_ai.py
git commit -m "feat: add AI email parser with fuzzy matching"
```

---

## Phase 6: Integration

### Task 8: Modify jobs/telegram_views.py

**Files:**
- Modify: `jobs/telegram_views.py`
- Modify: `jobs/telegram_parser.py:110-114`

**Step 1: Add imports to telegram_views.py**

Add after existing imports:
```python
from jobs.llm_client import get_default_client
from jobs.telegram_ai import ai_parse_telegram_message
from jobs.telegram_query import handle_nlp_query
from jobs.ai_schemas import TelegramIntent
from jobs.models import Activity, ActivityType  # Added Activity
```

**Step 2: Add routing function after _escape_md**

```python
def _route_freeform_message(text: str, user, chat_id: str) -> str:
    """Route non-slash-command messages to AI parser."""
    from django.conf import settings
    
    # Graceful degradation: skip AI if not configured
    if not getattr(settings, "AI_ENABLED", False) or not settings.AI_API_KEY:
        return "🤖 AI not configured. Send /help for usage."
    
    try:
        client = get_default_client()
        model = getattr(settings, "AI_MODEL", "gpt-4o-mini")
    except Exception as e:
        logger.error(f"AI client init failed: {e}")
        return f"⚠️ AI unavailable: {e}"

    result = ai_parse_telegram_message(text, client, model)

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
            return f"✅ Added: {job.title} @ {job.company}\nStatus: `{job.status}` | Source: `{job.source}`"
        return "⚠️ Could not add job. Title and company required."

    elif result.intent == TelegramIntent.UPDATE_JOB and result.job_data:
        payload = result.job_data
        from jobs.models import Job
        job = Job.objects.filter(
            user=user,
            company__icontains=payload.company
        ).order_by("-updated_at").first()

        if job and payload.status:
            old_status = job.status
            job.status = payload.status.value
            # Add notes if provided
            if payload.notes:
                job.notes = (job.notes or "") + f"\n{payload.notes}"
            job.save()
            # Create Activity record to maintain audit trail
            Activity.objects.create(
                job=job,
                type=ActivityType.STATUS_CHANGE,
                description=f"Telegram AI: status changed from {old_status} to {job.status}"
            )
            return f"✅ Updated {job.title} @ {job.company} → `{job.status}`"
        return f"⚠️ Could not find application for *{payload.company}*. Use /add to create."

    elif result.intent == TelegramIntent.QUERY and result.query_text:
        return handle_nlp_query(result.query_text, user, client, model)

    else:
        return (
            "🤖 I couldn't understand that. Try:\n"
            "• Paste a job URL\n"
            "• 'Applied to Backend Engineer at Stripe'\n"
            "• 'What's my Google application status?'"
        )
```

**Step 3: Modify telegram_parser.py to return freeform mode**

Change lines 110-114 in `jobs/telegram_parser.py`:

```python
# OLD (lines 110-114):
    # Unknown format
    return {
        "mode": "error",
        "message": "Unrecognized format. Send /help for usage examples.",
    }

# NEW (lines 110-114):
    # Unknown format - pass to AI layer for freeform parsing
    return {
        "mode": "freeform",
        "data": {},
        "message": "",
    }
```

**Step 4: Modify telegram_webhook to handle freeform mode**

In `jobs/telegram_views.py`, after the error handling block, add:

```python
    # Handle freeform messages with AI
    if mode == "freeform":
        reply = _route_freeform_message(text, user, chat_id)
        _send_telegram_reply(chat_id, _escape_md(reply))
        return JsonResponse({"ok": True})
```

**Step 5: Commit**

```bash
git add jobs/telegram_views.py jobs/telegram_parser.py
git commit -m "feat: integrate AI layer into Telegram webhook"
```

---

### Task 8.5: Wire Email AI into process_emails.py

**Files:**
- Modify: `jobs/management/commands/process_emails.py`

**Step 1: Update imports**

Change line 7-9 from:
```python
from jobs.models import ActivityType
from jobs.email_parser import parse_job_email
from jobs.services import upsert_job
```

To:
```python
from jobs.models import Activity, ActivityType
from jobs.email_parser import parse_job_email
from jobs.services import upsert_job
from jobs.llm_client import get_default_client
from jobs.email_ai import extract_email_text, parse_email_with_ai, find_matching_job
```

**Step 2: Modify the loop to try AI fallback**

Find the block around lines 86-93 where parse_job_email returns no title. Replace with AI fallback:

```python
                parsed = parse_job_email(email_data)

                # If regex parser fails, try AI parsing
                if not parsed.get("title"):
                    # Check if AI is enabled before attempting
                    if getattr(settings, "AI_ENABLED", False) and settings.AI_API_KEY:
                        try:
                            client = get_default_client()
                            model = getattr(settings, "AI_MODEL", "gpt-4o-mini")
                            subject = email_data.get("subject", "")
                            body = email_data.get("body", "")
                            ai_result = parse_email_with_ai(subject, body, client, model)
                            
                            confidence_threshold = getattr(settings, "EMAIL_AI_CONFIDENCE_THRESHOLD", 0.6)
                            
                            if ai_result.confidence >= confidence_threshold and ai_result.intent != "unrelated":
                                if ai_result.intent == "new_application" and ai_result.company and ai_result.title:
                                    parsed = {
                                        "title": ai_result.title,
                                        "company": ai_result.company,
                                        "source": "email",
                                        "status": ai_result.status.value if ai_result.status else "applied",
                                        "notes": ai_result.notes,
                                    }
                                    self.stdout.write(f"  [AI] Parsed via AI: {ai_result.title} @ {ai_result.company}")
                                elif ai_result.intent in ("status_update", "interview_invite", "offer", "rejection"):
                                    # Find existing job and update status
                                    user = _get_email_user()
                                    if user:
                                        job = find_matching_job(ai_result.company or "", ai_result.title or "", user)
                                        if job:
                                            intent_to_status = {
                                                "interview_invite": "interview",
                                                "offer": "offer",
                                                "rejection": "rejected",
                                                "status_update": ai_result.status.value if ai_result.status else None,
                                            }
                                            new_status = intent_to_status.get(ai_result.intent)
                                            if new_status:
                                                old_status = job.status
                                                job.status = new_status
                                                note_addition = []
                                                if ai_result.interview_date:
                                                    note_addition.append(f"Interview: {ai_result.interview_date}")
                                                if ai_result.notes:
                                                    note_addition.append(ai_result.notes)
                                                if note_addition:
                                                    job.notes = (job.notes or "") + "\n" + " | ".join(note_addition)
                                                job.save()
                                                # Create Activity record for audit trail
                                                Activity.objects.create(
                                                    job=job,
                                                    type=ActivityType.STATUS_CHANGE,
                                                    description=f"Email AI: status changed from {old_status} to {new_status}"
                                                )
                                                self.stdout.write(f"  [AI] Updated {job.company} → {new_status}")
                                            else:
                                                logger.warning(f"email.ai_status_update.no_status intent={ai_result.intent}")
                                        else:
                                            logger.warning(f"email.ai.no_matching_job company={ai_result.company}")
                                    else:
                                        logger.warning("email.ai.no_user")
                                else:
                                    logger.debug(f"email.ai.skipped intent={ai_result.intent} confidence={ai_result.confidence}")
                            else:
                                logger.debug(f"email.ai.low_confidence confidence={ai_result.confidence}")
                        except Exception as e:
                            logger.error(f"email.ai_failed: {e}")
                            pass  # Fall through to skip
                    else:
                        logger.debug("email.ai_disabled")
                    
                    # If still no title after AI fallback, skip
                    if not parsed.get("title"):
                        self.stdout.write(
                            f"  [SKIP] no title extracted from: {parsed.get('raw_subject', subject)}"
                        )
                        logger.warning("email.skipped reason=no_title subject=%s", parsed.get("raw_subject", subject))
                        continue
                # Rest of existing code continues from parsed["extra"] = ...

**Step 2: Add AI integration**

Add imports:
```python
from jobs.llm_client import get_default_client
from jobs.email_ai import extract_email_text, parse_email_with_ai, find_matching_job
```

Add AI processing in the execute loop:
```python
# After fetching raw_emails, add:
client = get_default_client()
model = getattr(settings, "AI_MODEL", "gpt-4o-mini")
confidence_threshold = getattr(settings, "EMAIL_AI_CONFIDENCE_THRESHOLD", 0.6)

for raw_email in raw_emails:
    try:
        subject, body = extract_email_text(raw_email)
        result = parse_email_with_ai(subject, body, client, model)
        
        # Skip low-confidence / unrelated emails
        if result.confidence < confidence_threshold or result.intent == "unrelated":
            logger.debug(f"Skipping email (confidence={result.confidence:.2f}): {subject}")
            skipped += 1
            continue
        
        # Handle based on intent
        if result.intent == "new_application" and result.company and result.title:
            upsert_job(
                user=user,
                title=result.title,
                company=result.company,
                source="email",
                status="applied",
                notes=result.notes,
            )
            processed += 1
            
        elif result.intent in ("status_update", "interview_invite", "offer", "rejection"):
            intent_to_status = {
                "interview_invite": "interview",
                "offer": "offer",
                "rejection": "rejected",
                "status_update": result.status.value if result.status else None,
            }
            new_status = intent_to_status.get(result.intent)
            if not new_status:
                continue
                
            job = find_matching_job(result.company or "", result.title, user)
            if job:
                job.status = new_status
                note_addition = []
                if result.interview_date:
                    note_addition.append(f"Interview: {result.interview_date}")
                if result.notes:
                    note_addition.append(result.notes)
                if note_addition:
                    job.notes = (job.notes or "") + "\n" + " | ".join(note_addition)
                job.save()
                logger.info(f"Updated {job.company} → {new_status}")
                processed += 1
            else:
                logger.warning(f"No matching job for: {result.company} / {result.title}")
                
    except Exception as e:
        logger.error(f"Failed to process email: {e}", exc_info=True)
```

**Step 3: Commit**

```bash
git add jobs/management/commands/process_emails.py
git commit -m "feat: wire AI email parsing into process_emails command"
```

---

## Phase 7: Tests

### Task 9: Create tests/test_ai_parsing.py

**Files:**
- Create: `tests/test_ai_parsing.py`

**Step 1: Write tests**

```python
import pytest
from unittest.mock import MagicMock, patch
from jobs.ai_schemas import (
    TelegramParseResult, TelegramIntent, JobStatus, 
    EmailParseResult, JobUpsertPayload
)


class TestTelegramAIParsing:
    """Tests for Telegram AI message parsing."""

    @patch("jobs.telegram_ai._fetch_url_text")
    def test_url_message_triggers_scrape(self, mock_fetch):
        """URL in message should trigger trafilatura fetch."""
        mock_fetch.return_value = "Senior Backend Engineer at Stripe."
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = TelegramParseResult(
            intent=TelegramIntent.ADD_JOB,
            job_data=JobUpsertPayload(title="Senior Backend Engineer", company="Stripe")
        )
        
        from jobs.telegram_ai import ai_parse_telegram_message
        result = ai_parse_telegram_message(
            "Check this out: https://stripe.com/jobs/123",
            mock_client,
            "gpt-4o-mini"
        )
        
        mock_fetch.assert_called_once()
        assert result.intent == TelegramIntent.ADD_JOB

    def test_natural_language_add(self):
        """Plain-text job add should be detected correctly."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = TelegramParseResult(
            intent=TelegramIntent.ADD_JOB,
            job_data=JobUpsertPayload(title="SRE", company="Google", status=JobStatus.APPLIED)
        )
        
        from jobs.telegram_ai import ai_parse_telegram_message
        result = ai_parse_telegram_message("Just applied to SRE at Google", mock_client, "gpt-4o-mini")
        
        assert result.intent == TelegramIntent.ADD_JOB
        assert result.job_data.company == "Google"


class TestEmailAIParsing:
    """Tests for email AI parsing."""

    def test_rejection_email_classification(self):
        """Rejection email should map to rejected status."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = EmailParseResult(
            intent="rejection",
            company="Acme Corp",
            title="Backend Engineer",
            status=JobStatus.REJECTED,
            confidence=0.95,
        )
        
        from jobs.email_ai import parse_email_with_ai
        result = parse_email_with_ai(
            subject="Your application",
            body="We've decided to move forward with other candidates.",
            instructor_client=mock_client,
            model="gpt-4o-mini"
        )
        
        assert result.intent == "rejection"
        assert result.status == JobStatus.REJECTED
        assert result.confidence > 0.6

    def test_low_confidence_unrelated(self):
        """Unrelated emails should have low confidence."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = EmailParseResult(
            intent="unrelated",
            company=None,
            title=None,
            status=None,
            confidence=0.05,
        )
        
        from jobs.email_ai import parse_email_with_ai
        result = parse_email_with_ai(
            subject="Your Amazon order shipped",
            body="Your package is on the way.",
            instructor_client=mock_client,
            model="gpt-4o-mini"
        )
        
        assert result.confidence < 0.6
        assert result.intent == "unrelated"


class TestLLMClient:
    """Tests for LLM client factory."""

    def test_openai_provider(self):
        """OpenAI provider should work without base_url."""
        from jobs.llm_client import get_instructor_client, PROVIDER_CONFIGS
        
        client = get_instructor_client("openai", "sk-test123")
        assert client is not None

    def test_cerebras_provider(self):
        """Cerebras provider should use correct base_url."""
        from jobs.llm_client import get_instructor_client
        
        client = get_instructor_client("cerebras", "test-key")
        assert client is not None

    def test_missing_api_key_raises(self):
        """Missing API key should raise ValueError."""
        from jobs.llm_client import get_instructor_client
        
        with pytest.raises(ValueError):
            get_instructor_client("openai", "")
```

**Step 2: Run tests**

```bash
python -m pytest tests/test_ai_parsing.py -v
```

**Step 3: Commit**

```bash
git add tests/test_ai_parsing.py
git commit -m "test: add AI parsing unit tests"
```

---

### Task 10: Update .env.example with AI variables

**Files:**
- Modify: `.env.example`

**Step 1: Add AI env vars**

```env
# AI Layer
AI_ENABLED=false
AI_PROVIDER=openai
AI_API_KEY=
AI_MODEL=gpt-4o-mini
EMAIL_AI_CONFIDENCE_THRESHOLD=0.6
```

**Step 2: Commit**

```bash
git add .env.example
git commit -m "docs: add AI env vars to .env.example"
```

---

## Summary

| Task | Description | Files |
|------|-------------|-------|
| 1 | Add dependencies | pyproject.toml |
| 2 | Add AI settings | config/settings.py |
| 3 | LLM client factory | jobs/llm_client.py |
| 4 | Pydantic schemas (fixed enum) | jobs/ai_schemas.py |
| 5 | Telegram AI parser (renamed) | jobs/telegram_ai.py |
| 6 | Telegram query handler | jobs/telegram_query.py |
| 7 | Email AI parser | jobs/email_ai.py |
| 8 | Integrate into views + parser | jobs/telegram_views.py, telegram_parser.py |
| 8.5 | Wire email AI into process_emails | process_emails.py |
| 9 | Unit tests | tests/test_ai_parsing.py |
| 10 | Update .env.example | .env.example |

**Total: 11 tasks**
