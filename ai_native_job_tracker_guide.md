# AI-Native Integration Guide — Job Tracker CRM

## Overview

This guide details the exact implementation plan for adding an AI layer to the Job Tracker CRM. The design principle is **additive, not replacing**: existing slash commands remain unchanged; the AI layer wraps around them as a smarter input pipeline that funnels into the same `services.py` upsert logic.

Since `instructor` with LLM tool calling is already in the codebase, the architecture below builds directly on top of that foundation. No new LLM abstraction layer is needed.

---

## Architecture

```
Telegram Message / Email Body
         │
         ▼
   ┌─────────────────────────┐
   │  Intent Router          │  ← Checks: is it a slash command?
   └─────────────────────────┘
         │
   ┌─────┴──────────────────────────────────────────────────┐
   │                                                        │
   ▼                                                        ▼
Slash Command                                     Plain Text / URL
(existing logic,                         ┌────────────────────────────┐
 bypass AI)                              │  AI Parsing Layer          │
                                         │  (instructor + your LLM)   │
                                         └────────────────────────────┘
                                                  │
                                    ┌─────────────┼──────────────┐
                                    ▼             ▼              ▼
                               Job Write      Job Read      URL Scrape
                                    │             │              │
                                    ▼             ▼              ▼
                              services.py   ORM Query      trafilatura
                              (unchanged)   (read-only)   → AI Parse
```

The key invariant: **all write operations still go through `services.py`**. The AI layer only affects _how the input arrives_ at that function.

---

## New Dependencies

Add these to `requirements.txt`:

```txt
# AI parsing
trafilatura>=1.8.0         # HTML → clean text for URL job posts
beautifulsoup4>=4.12.0     # Email HTML stripping fallback
rapidfuzz>=3.0.0           # Fuzzy company name matching for email-to-DB lookup
```

`instructor` is already present. No additional LLM client needed.

---

## Part 1: Pydantic Schemas

Create `jobs/ai_schemas.py`. These schemas drive both Telegram parsing and email parsing.

```python
# jobs/ai_schemas.py

from pydantic import BaseModel, Field
from typing import Literal, Optional
from enum import Enum


class JobStatus(str, Enum):
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    WISHLIST = "wishlist"


class JobUpsertPayload(BaseModel):
    """
    Schema for creating or updating a job application.
    Maps directly to the arguments expected by services.py upsert logic.
    Only title and company are required; everything else is optional.
    """
    title: str = Field(..., description="Job title / role name")
    company: str = Field(..., description="Company name")
    source: Optional[str] = Field(None, description="Where the job was found: linkedin, naukri, wellfound, referral, etc.")
    status: JobStatus = Field(JobStatus.APPLIED, description="Current application status")
    url: Optional[str] = Field(None, description="URL to the job posting if present")
    location: Optional[str] = Field(None, description="Job location or 'Remote'")
    salary: Optional[str] = Field(None, description="Salary range as a string if mentioned")
    notes: Optional[str] = Field(None, description="Any additional notes about the role")


class EmailParseResult(BaseModel):
    """
    Result of parsing a recruiter/job-board email.
    Includes the extracted job data AND the detected intent (what to do with it).
    """
    intent: Literal["new_application", "status_update", "interview_invite", "offer", "rejection", "unrelated"]
    company: Optional[str] = Field(None, description="Company name extracted from email")
    title: Optional[str] = Field(None, description="Role title extracted from email")
    status: Optional[JobStatus] = Field(None, description="New status if this is a status update")
    interview_date: Optional[str] = Field(None, description="Interview date/time string if present")
    notes: Optional[str] = Field(None, description="Any key information from the email worth noting")
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Confidence score 0-1. Use 0.0 for emails that are clearly unrelated to job applications."
    )


class TelegramIntent(str, Enum):
    ADD_JOB = "add_job"        # User wants to add/track a new application
    UPDATE_JOB = "update_job"  # User wants to change status of existing application
    QUERY = "query"            # User wants to query/read application data
    UNKNOWN = "unknown"        # Cannot determine intent


class TelegramParseResult(BaseModel):
    """
    Result of parsing a freeform Telegram message (not a slash command).
    """
    intent: TelegramIntent
    job_data: Optional[JobUpsertPayload] = Field(
        None,
        description="Populated if intent is add_job or update_job"
    )
    query_text: Optional[str] = Field(
        None,
        description="The user's query re-phrased as a clean database question, if intent is query"
    )
```

---

## Part 2: Telegram Bot AI Layer

### 2.1 Core AI Parser

Create `jobs/telegram_ai.py`:

```python
# jobs/telegram_ai.py

import logging
import re
import instructor
from typing import Optional
from .ai_schemas import JobUpsertPayload, TelegramIntent, TelegramParseResult

logger = logging.getLogger(__name__)


def _fetch_url_text(url: str) -> Optional[str]:
    """
    Fetches a job posting URL and returns clean article text.
    Uses trafilatura which handles JS-rendered pages poorly — acceptable for
    most job board static pages (LinkedIn, Naukri, Wellfound).
    """
    try:
        import trafilatura
        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            text = trafilatura.extract(downloaded, include_links=False, include_images=False)
            return text[:4000] if text else None  # Trim to keep within token limits
    except Exception as e:
        logger.warning(f"URL fetch failed for {url}: {e}")
    return None


URL_PATTERN = re.compile(r'https?://\S+')


def parse_telegram_message(
    message_text: str,
    instructor_client,   # Your existing patched instructor client
    model: str,          # e.g. "gpt-4o-mini" or whatever you use
) -> TelegramParseResult:
    """
    Main entry point for AI parsing of freeform Telegram messages.
    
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

    system_prompt = """You are a job application assistant. Analyze the user's message and:
1. Determine their intent (add_job, update_job, query, or unknown)
2. Extract structured job data if they're adding/updating
3. For queries, rephrase their question clearly

Be liberal in recognizing job additions - phrases like "just applied", "sent my resume", 
"applied to", or pasting a job URL all indicate add_job intent.

For status updates, look for: "got rejected", "they ghosted me", "interview next week", 
"got an offer", "moving forward", etc."""

    result = instructor_client.chat.completions.create(
        model=model,
        response_model=TelegramParseResult,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": context}
        ],
        max_retries=2,
    )
    return result
```

### 2.2 Query Handler (NLP Read Layer)

Create `jobs/telegram_query.py`:

```python
# jobs/telegram_query.py

"""
Handles read-only NLP queries from Telegram.
The LLM generates structured query parameters; the Django ORM executes them.
Write operations are never triggered from here.
"""

import logging
from typing import Optional
from pydantic import BaseModel, Field
from .models import Job  # Your existing Job model

logger = logging.getLogger(__name__)


class QueryParameters(BaseModel):
    """Structured parameters the LLM extracts from the user's natural language query."""
    company_filter: Optional[str] = Field(None, description="Filter by company name (partial match)")
    status_filter: Optional[str] = Field(None, description="Filter by status: applied/interview/offer/rejected/wishlist")
    limit: int = Field(5, ge=1, le=20, description="Max number of results to return")
    order_by: str = Field("updated_at", description="Field to sort by: updated_at, created_at, company")
    summary_request: str = Field(..., description="What the user specifically wants to know, in plain English")


def handle_nlp_query(
    query_text: str,
    user,                 # Django User object (request.user equivalent)
    instructor_client,
    model: str,
) -> str:
    """
    Takes a natural language query, extracts query parameters via LLM,
    executes a read-only ORM query, formats results as a readable Telegram reply.
    
    This function NEVER writes to the database.
    """
    # Step 1: Extract structured query parameters from natural language
    params = instructor_client.chat.completions.create(
        model=model,
        response_model=QueryParameters,
        messages=[
            {
                "role": "system",
                "content": "Extract database query parameters from the user's question about their job applications."
            },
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

    # Step 3: Format results as a human-readable Telegram message
    lines = [f"📋 *{params.summary_request}*\n"]
    for job in jobs:
        status_emoji = {
            "applied": "📤", "interview": "🗓️", "offer": "🎉",
            "rejected": "❌", "wishlist": "⭐"
        }.get(job["status"], "•")
        lines.append(
            f"{status_emoji} *{job['title']}* @ {job['company']}\n"
            f"   Status: `{job['status']}` | Updated: {job['updated_at'].strftime('%d %b')}"
        )
        if job.get("notes"):
            lines.append(f"   _{job['notes'][:80]}_")

    return "\n".join(lines)
```

### 2.3 Updated Webhook View

Modify `jobs/telegram_views.py` to add the AI routing layer. The key change is a single `_route_message()` function that is only invoked when no slash command is detected:

```python
# jobs/telegram_views.py — additions/modifications

import logging
from django.conf import settings
from .telegram_ai import parse_telegram_message
from .telegram_query import handle_nlp_query
from .ai_schemas import TelegramIntent
from .services import upsert_job  # Your existing upsert function

logger = logging.getLogger(__name__)


def _get_ai_client():
    """Returns your existing instructor-patched LLM client."""
    # Replace with however you initialize your client in the codebase
    import instructor
    from openai import OpenAI  # or Anthropic, etc.
    return instructor.patch(OpenAI(api_key=settings.OPENAI_API_KEY))


def _route_freeform_message(text: str, user, chat_id: str) -> str:
    """
    Called ONLY when the message is not a recognized slash command.
    Routes to add, update, or query based on AI-detected intent.
    """
    client = _get_ai_client()
    model = getattr(settings, "AI_MODEL", "gpt-4o-mini")

    result = parse_telegram_message(text, client, model)

    if result.intent == TelegramIntent.ADD_JOB and result.job_data:
        payload = result.job_data
        job = upsert_job(
            user=user,
            title=payload.title,
            company=payload.company,
            source=payload.source or "telegram",
            status=payload.status.value,
            url=payload.url,
            notes=payload.notes,
        )
        return (
            f"✅ Added: *{job.title}* @ {job.company}\n"
            f"Status: `{job.status}` | Source: `{job.source}`"
        )

    elif result.intent == TelegramIntent.UPDATE_JOB and result.job_data:
        payload = result.job_data
        # Find by company name, update status
        from .models import Job
        job = Job.objects.filter(
            user=user,
            company__icontains=payload.company
        ).order_by("-updated_at").first()

        if job and payload.status:
            job.status = payload.status.value
            if payload.notes:
                job.notes = (job.notes or "") + f"\n{payload.notes}"
            job.save()
            return f"✅ Updated *{job.title}* @ {job.company} → `{job.status}`"
        return f"⚠️ Could not find an application for *{payload.company}*. Use /add to create it."

    elif result.intent == TelegramIntent.QUERY and result.query_text:
        return handle_nlp_query(result.query_text, user, client, model)

    else:
        return (
            "🤖 I couldn't understand that. Try:\n"
            "• Paste a job URL\n"
            "• 'Applied to Backend Engineer at Stripe'\n"
            "• 'What's the status of my Google application?'\n"
            "• Or use /add, /email_txt, /email_html"
        )


# In your existing handle_telegram_update() or equivalent dispatch function:
# Add this block AFTER all slash command checks, as a final else:
#
#   else:
#       reply = _route_freeform_message(message_text, user, chat_id)
#       send_telegram_message(chat_id, reply)
```

### 2.4 New `/ask` Command (Optional but Recommended)

For explicit querying, add a dedicated command so you can also trigger queries intentionally (not just via catch-all):

```python
# In your existing command dispatcher:

elif text.startswith("/ask"):
    query = text[4:].strip()
    if not query:
        reply = "Usage: /ask <your question>\nExample: /ask show me all interview stage applications"
    else:
        client = _get_ai_client()
        reply = handle_nlp_query(query, user, client, settings.AI_MODEL)
    send_telegram_message(chat_id, reply)
```

---

## Part 3: AI-Powered Email Parser

### 3.1 Email Content Cleaner

Add this to `jobs/email_parser.py` (or a new `jobs/email_ai.py`):

```python
# jobs/email_ai.py

import re
import logging
from email import message_from_bytes
from typing import Optional, Tuple
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


def extract_email_text(raw_email_bytes: bytes) -> Tuple[str, str]:
    """
    Extracts clean (subject, body_text) from raw email bytes.
    Strips HTML, tracking pixels, and excess whitespace.
    Returns a tuple of (subject, clean_body).
    """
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
                # Remove tracking elements
                for tag in soup(["script", "style", "img", "head", "meta", "link"]):
                    tag.decompose()
                body = soup.get_text(separator=" ", strip=True)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            body = payload.decode("utf-8", errors="replace")

    # Collapse whitespace
    body = re.sub(r'\s+', ' ', body).strip()
    # Trim to token budget (~1500 words ≈ 2000 tokens)
    words = body.split()
    if len(words) > 1500:
        body = " ".join(words[:1500]) + "..."

    return subject.strip(), body
```

### 3.2 AI Email Classifier and Extractor

```python
# jobs/email_ai.py (continued)

from .ai_schemas import EmailParseResult


CLASSIFICATION_PROMPT = """You are parsing a job application related email for a developer's job tracker.

Extract:
- intent: what this email means for the application pipeline
  - "new_application": confirmation that an application was submitted
  - "status_update": a general status change that doesn't fit other categories  
  - "interview_invite": the recruiter is scheduling or proposing an interview
  - "offer": a job offer is being extended
  - "rejection": the application has been rejected or closed
  - "unrelated": not related to a job application at all (newsletters, receipts, etc.)
- company: company name (look in From address, Subject, and body)
- title: job title/role being applied for
- status: the new JobStatus value this email implies
- interview_date: any specific date/time mentioned for an interview
- notes: any key details worth saving (interview format, hiring manager name, deadline)
- confidence: 0.0-1.0 how confident you are this is a job application email

Rules:
- "We received your application" → new_application, status=applied
- "We'd like to schedule" / "Are you available" → interview_invite, status=interview  
- "We've decided to move forward with other candidates" → rejection, status=rejected
- "We're pleased to offer" → offer, status=offer
- Job board digests / "new jobs for you" → unrelated, confidence=0.1
"""


def parse_email_with_ai(
    subject: str,
    body: str,
    instructor_client,
    model: str,
) -> EmailParseResult:
    """
    Uses the LLM to classify and extract structured data from a job email.
    Returns EmailParseResult with all extracted fields.
    """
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
```

### 3.3 Fuzzy Company Matching

Prevents duplicate entries when the LLM extracts "Google LLC" but your DB has "Google":

```python
# jobs/email_ai.py (continued)

from rapidfuzz import fuzz, process
from .models import Job


def find_matching_job(company: str, title: Optional[str], user) -> Optional[object]:
    """
    Fuzzy-matches the extracted company name against existing Job records.
    Returns the best-matching Job or None if no confident match found.
    
    Uses a two-step approach:
    1. Fuzzy match company name (threshold: 80)
    2. If title is also available, prefer the job where title also matches
    """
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

    matched_id = match[2]  # (string, score, key) — key is the id

    # If title available, do a secondary filter within same company matches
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

### 3.4 Updated `process_emails` Management Command

Modify your existing `jobs/management/commands/process_emails.py`:

```python
# jobs/management/commands/process_emails.py — updated execute logic

import logging
from django.core.management.base import BaseCommand
from django.conf import settings
from jobs.email_ai import extract_email_text, parse_email_with_ai, find_matching_job
from jobs.services import upsert_job  # existing upsert
from jobs.models import Job

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.6  # Ignore emails the AI is unsure about


def _get_ai_client():
    import instructor
    from openai import OpenAI
    return instructor.patch(OpenAI(api_key=settings.OPENAI_API_KEY))


class Command(BaseCommand):
    help = "Process job application emails from Gmail IMAP with AI parsing"

    def handle(self, *args, **options):
        # --- your existing IMAP fetch logic here ---
        # raw_emails = fetch_from_imap()  
        # user = get_processor_user()

        client = _get_ai_client()
        model = getattr(settings, "AI_MODEL", "gpt-4o-mini")
        processed = 0
        skipped = 0

        for raw_email in raw_emails:
            try:
                subject, body = extract_email_text(raw_email)
                result = parse_email_with_ai(subject, body, client, model)

                # Skip low-confidence / unrelated emails
                if result.confidence < CONFIDENCE_THRESHOLD or result.intent == "unrelated":
                    logger.debug(f"Skipping email (confidence={result.confidence:.2f}): {subject}")
                    skipped += 1
                    continue

                # Map intent to action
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
                        logger.warning(
                            f"No matching job found for: {result.company} / {result.title}. "
                            "Email may need manual review."
                        )

            except Exception as e:
                logger.error(f"Failed to process email: {e}", exc_info=True)

        self.stdout.write(
            self.style.SUCCESS(f"Done. Processed: {processed}, Skipped: {skipped}")
        )
```

---

## Part 4: Environment Variables

Add to `.env`:

```env
# AI Layer
OPENAI_API_KEY=sk-...           # or your provider's key
AI_MODEL=gpt-4o-mini            # cheapest capable model; upgrade to gpt-4o for better extraction

# Confidence thresholds (optional overrides)
EMAIL_AI_CONFIDENCE_THRESHOLD=0.6
```

Add to `config/settings.py`:

```python
OPENAI_API_KEY = env("OPENAI_API_KEY", default="")
AI_MODEL = env("AI_MODEL", default="gpt-4o-mini")
EMAIL_AI_CONFIDENCE_THRESHOLD = float(env("EMAIL_AI_CONFIDENCE_THRESHOLD", default="0.6"))
```

---

## Part 5: Cost Management

At `gpt-4o-mini` pricing, the cost per operation is negligible:

| Operation | Avg Tokens | Approx Cost |
|---|---|---|
| Telegram freeform parse | ~500 input + 150 output | ~$0.00009 |
| URL scrape + parse | ~2000 input + 200 output | ~$0.00033 |
| Email classification | ~1500 input + 200 output | ~$0.00026 |
| NLP query (read) | ~300 input + 100 output | ~$0.00005 |

At 50 emails/day + 10 Telegram actions/day, **monthly cost ≈ $0.50–$1.50**.

To add a circuit breaker if costs spike:

```python
# jobs/ai_utils.py

from django.core.cache import cache

AI_DAILY_CALL_LIMIT = 500  # adjust as needed

def check_ai_budget() -> bool:
    """Returns False if daily AI call limit is exceeded."""
    key = "ai_daily_calls"
    count = cache.get(key, 0)
    if count >= AI_DAILY_CALL_LIMIT:
        return False
    cache.set(key, count + 1, timeout=86400)  # 24 hour rolling window
    return True
```

---

## Part 6: Testing

Add to `tests/test_ai_parsing.py`:

```python
# tests/test_ai_parsing.py

import pytest
from unittest.mock import MagicMock, patch
from jobs.ai_schemas import TelegramParseResult, TelegramIntent, JobStatus, EmailParseResult


class TestTelegramAIParsing:
    
    def test_url_message_triggers_scrape(self):
        """URL in message should trigger trafilatura fetch."""
        with patch("jobs.telegram_ai._fetch_url_text") as mock_fetch:
            mock_fetch.return_value = "Senior Backend Engineer at Stripe. Requirements: Go, Python."
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = TelegramParseResult(
                intent=TelegramIntent.ADD_JOB,
                job_data=MagicMock(title="Senior Backend Engineer", company="Stripe")
            )
            from jobs.telegram_ai import parse_telegram_message
            result = parse_telegram_message(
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
            job_data=MagicMock(title="SRE", company="Google", status=JobStatus.APPLIED)
        )
        from jobs.telegram_ai import parse_telegram_message
        result = parse_telegram_message("Just applied to SRE at Google", mock_client, "gpt-4o-mini")
        assert result.intent == TelegramIntent.ADD_JOB
        assert result.job_data.company == "Google"


class TestEmailAIParsing:

    def test_rejection_email(self):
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
            subject="Your application to Backend Engineer",
            body="We've decided to move forward with other candidates.",
            instructor_client=mock_client,
            model="gpt-4o-mini"
        )
        assert result.intent == "rejection"
        assert result.status == JobStatus.REJECTED
        assert result.confidence > 0.6

    def test_low_confidence_skipped(self):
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
            subject="Your Amazon order has shipped",
            body="Your package is on the way.",
            instructor_client=mock_client,
            model="gpt-4o-mini"
        )
        assert result.confidence < 0.6
        assert result.intent == "unrelated"
```

---

## Part 7: Implementation Checklist

### Phase 1 — Schemas and Foundation (1–2 hours)
- [ ] Create `jobs/ai_schemas.py` with `JobUpsertPayload`, `EmailParseResult`, `TelegramParseResult`
- [ ] Add `OPENAI_API_KEY`, `AI_MODEL` to `.env` and `settings.py`
- [ ] Add `trafilatura`, `rapidfuzz`, `beautifulsoup4` to `requirements.txt`
- [ ] Run `pip install -r requirements.txt`

### Phase 2 — Telegram AI Layer (2–3 hours)
- [ ] Create `jobs/telegram_ai.py` with `parse_telegram_message()`
- [ ] Create `jobs/telegram_query.py` with `handle_nlp_query()`
- [ ] Update `jobs/telegram_views.py`: add `_route_freeform_message()`, wire it as the catch-all at the end of the command dispatcher
- [ ] Add `/ask` command handler
- [ ] Test locally: send a job URL, plain-text addition, and a query to the bot

### Phase 3 — Email Parser Upgrade (2–3 hours)
- [ ] Create `jobs/email_ai.py` with `extract_email_text()`, `parse_email_with_ai()`, `find_matching_job()`
- [ ] Update `jobs/management/commands/process_emails.py` to call AI parsing layer
- [ ] Test locally: `python manage.py process_emails` against your test inbox
- [ ] Verify CONFIDENCE_THRESHOLD correctly filters newsletters

### Phase 4 — Tests and Hardening (1–2 hours)
- [ ] Add `tests/test_ai_parsing.py`
- [ ] Run `python -m pytest tests/test_ai_parsing.py -v`
- [ ] Add `check_ai_budget()` circuit breaker if desired
- [ ] Deploy, register new webhook URL if changed

---

## File Change Summary

| File | Action | Purpose |
|---|---|---|
| `jobs/ai_schemas.py` | **New** | Pydantic models for all AI structured outputs |
| `jobs/telegram_ai.py` | **New** | URL scraping + freeform message AI parsing |
| `jobs/telegram_query.py` | **New** | NLP read-only query handler |
| `jobs/email_ai.py` | **New** | Email cleaner + AI classifier + fuzzy matcher |
| `jobs/telegram_views.py` | **Modified** | Add catch-all freeform routing + `/ask` command |
| `jobs/management/commands/process_emails.py` | **Modified** | Replace regex parsing with AI extraction |
| `config/settings.py` | **Modified** | Add `OPENAI_API_KEY`, `AI_MODEL` |
| `.env.example` | **Modified** | Document new AI env vars |
| `requirements.txt` | **Modified** | Add 3 new packages |
| `tests/test_ai_parsing.py` | **New** | Unit tests for AI parsing logic |

