"""Shared AI service layer for command parsing."""

import logging
from typing import Optional

import openai
from django.conf import settings
from pydantic import BaseModel
from rapidfuzz import fuzz, process

from jobs.ai_schemas import (
    IntentClassification,
    JobUpsertPayload,
    NotePayload,
    JobUpdatePayload,
    TelegramIntent,
)
from jobs.llm_client import get_default_client
from jobs.models import Job
from jobs.services import find_job_fuzzy

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.5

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


class QueryRephrase(BaseModel):
    """Schema for rephrasing queries."""

    rephrased: str


def _classify_intent(message_text: str, client, model: str) -> IntentClassification:
    """Stage 1: Classify user intent using LLM with confidence scoring."""
    try:
        result = client.chat.completions.create(
            model=model,
            response_model=IntentClassification,
            messages=[
                {"role": "system", "content": INTENT_SYSTEM},
                {"role": "user", "content": message_text},
            ],
            temperature=0.1,
            max_retries=1,
        )
        safe_reasoning = (
            result.reasoning[:200].replace("\n", " ").replace("\r", "")
            if result.reasoning
            else ""
        )
        safe_company = (
            result.target_company[:100].replace("\n", " ").replace("\r", "")
            if result.target_company
            else ""
        )
        safe_title = (
            result.target_title[:100].replace("\n", " ").replace("\r", "")
            if result.target_title
            else ""
        )
        logger.info(
            "ai_service.classify_intent intent=%s confidence=%.2f reasoning=%s "
            "company=%s title=%s",
            result.intent.value,
            result.confidence,
            safe_reasoning,
            safe_company,
            safe_title,
        )
        return result
    except openai.APITimeoutError as e:
        logger.error("ai_service.classify_intent_timeout model=%s error=%s", model, e)
        return IntentClassification(
            intent=TelegramIntent.UNKNOWN,
            confidence=0.0,
            reasoning=f"LLM timeout: {e}",
            target_company=None,
            target_title=None,
        )
    except openai.RateLimitError as e:
        logger.error(
            "ai_service.classify_intent_rate_limited model=%s error=%s", model, e
        )
        return IntentClassification(
            intent=TelegramIntent.UNKNOWN,
            confidence=0.0,
            reasoning=f"LLM rate limited: {e}",
            target_company=None,
            target_title=None,
        )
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
    """Stage 3 for ADD_JOB intent: Extract structured job data."""
    try:
        result = client.chat.completions.create(
            model=model,
            response_model=JobUpsertPayload,
            messages=[
                {"role": "system", "content": ADD_JOB_SYSTEM},
                {"role": "user", "content": message_text},
            ],
            temperature=0.3,
            max_retries=1,
        )
        safe_title = (
            result.title[:100].replace("\n", " ").replace("\r", "")
            if result.title
            else ""
        )
        safe_company = (
            result.company[:100].replace("\n", " ").replace("\r", "")
            if result.company
            else ""
        )
        logger.info(
            "ai_service.extract_job_data title=%s company=%s",
            safe_title,
            safe_company,
        )
        return result
    except (openai.APITimeoutError, openai.RateLimitError) as e:
        logger.error(
            "ai_service.extract_job_data_llm_error model=%s error=%s", model, e
        )
        raise
    except Exception as e:
        logger.error("ai_service.extract_job_data_failed error=%s", e)
        raise


def _extract_note_data(message_text: str, client, model: str) -> NotePayload:
    """Stage 3 for ADD_NOTE intent: Extract note content."""
    try:
        result = client.chat.completions.create(
            model=model,
            response_model=NotePayload,
            messages=[
                {"role": "system", "content": ADD_NOTE_SYSTEM},
                {"role": "user", "content": message_text},
            ],
            temperature=0.3,
            max_retries=1,
        )
        safe_note = (
            result.note_text[:100].replace("\n", " ").replace("\r", "")
            if result.note_text
            else "empty"
        )
        logger.info("ai_service.extract_note_data text=%s", safe_note)
        return result
    except (openai.APITimeoutError, openai.RateLimitError) as e:
        logger.error(
            "ai_service.extract_note_data_llm_error model=%s error=%s", model, e
        )
        raise
    except Exception as e:
        logger.error("ai_service.extract_note_data_failed error=%s", e)
        raise


def _extract_update_data(message_text: str, client, model: str) -> JobUpdatePayload:
    """Stage 3 for UPDATE_JOB intent: Extract status change data."""
    try:
        result = client.chat.completions.create(
            model=model,
            response_model=JobUpdatePayload,
            messages=[
                {"role": "system", "content": UPDATE_JOB_SYSTEM},
                {"role": "user", "content": message_text},
            ],
            temperature=0.3,
            max_retries=1,
        )
        safe_status = result.new_status.value if result.new_status else "none"
        logger.info("ai_service.extract_update_data status=%s", safe_status)
        return result
    except (openai.APITimeoutError, openai.RateLimitError) as e:
        logger.error(
            "ai_service.extract_update_data_llm_error model=%s error=%s", model, e
        )
        raise
    except Exception as e:
        logger.error("ai_service.extract_update_data_failed error=%s", e)
        raise


def _extract_query_text(message_text: str, client, model: str) -> str:
    """Stage 3 for QUERY intent: Rephrase as structured query."""
    try:
        result = client.chat.completions.create(
            model=model,
            response_model=QueryRephrase,
            messages=[
                {"role": "system", "content": QUERY_SYSTEM},
                {"role": "user", "content": message_text},
            ],
            temperature=0.1,
            max_retries=1,
        )
        safe_rephrased = (
            result.rephrased[:100].replace("\n", " ").replace("\r", "")
            if result.rephrased
            else ""
        )
        logger.info("ai_service.extract_query_text query=%s", safe_rephrased)
        return result.rephrased
    except (openai.APITimeoutError, openai.RateLimitError) as e:
        logger.error(
            "ai_service.extract_query_text_llm_error model=%s error=%s", model, e
        )
        raise
    except Exception as e:
        logger.error("ai_service.extract_query_text_failed error=%s", e)
        raise


def _get_job_suggestions(user, company_partial: str) -> list:
    """Use rapidfuzz to find similar jobs."""
    existing_jobs = list(Job.objects.filter(user=user).values("id", "company", "title"))
    if not existing_jobs:
        return []

    company_choices = {str(j["id"]): j["company"] for j in existing_jobs}
    matches = process.extract(
        company_partial,
        company_choices,
        scorer=fuzz.token_sort_ratio,
        score_cutoff=60,
        limit=5,
    )

    suggestions = []
    for match in matches:
        company_name = match[0]
        score = match[1]
        matched_id = match[2]
        job = next((j for j in existing_jobs if str(j["id"]) == matched_id), None)
        if job:
            suggestions.append(
                {
                    "id": str(job["id"]),
                    "company": job["company"],
                    "title": job["title"],
                    "score": score,
                }
            )

    return suggestions


def _execute_query(user, query_text: str) -> list:
    """Execute simple keyword-based query."""
    query_lower = query_text.lower()

    status_map = {
        "saved": "saved",
        "applied": "applied",
        "assessment": "assessment",
        "interview": "interview",
        "offer": "offer",
        "rejected": "rejected",
        "ghosted": "ghosted",
        "archived": "archived",
    }

    jobs_query = Job.objects.filter(user=user)

    target_status = None
    for status_key, status_value in status_map.items():
        if status_key in query_lower:
            target_status = status_value
            break

    if target_status:
        jobs_query = jobs_query.filter(status=target_status)

    if " at " in query_lower:
        company_part = query_lower.split(" at ")[-1].strip()
        if company_part:
            jobs_query = jobs_query.filter(company__icontains=company_part)

    results = []
    for job in jobs_query.order_by("-updated_at")[:50]:
        results.append(
            {
                "id": str(job.id),
                "title": job.title,
                "company": job.company,
                "status": job.status,
                "location": job.location,
                "salary_range": job.salary_range,
                "applied_at": job.applied_at.isoformat() if job.applied_at else None,
                "updated_at": job.updated_at.isoformat(),
            }
        )

    return results


def parse_command(message: str, user) -> dict:
    """Main entry point for parsing AI commands.

    Stage 1: Classify intent
    Stage 2 & 3: Route by intent and extract data

    Returns:
        dict with status, intent, and relevant data
    """
    if not settings.AI_ENABLED:
        return {
            "status": "error",
            "message": "AI is not enabled. Set AI_ENABLED=true in settings.",
        }

    try:
        client = get_default_client()
        model = settings.AI_MODEL
    except Exception as e:
        logger.error("ai_service.client_init_failed error=%s", e)
        return {
            "status": "error",
            "message": f"Failed to initialize AI client: {e}",
        }

    classification = _classify_intent(message, client, model)

    if (
        classification.confidence == 0.0
        and classification.reasoning
        and (
            "timeout" in classification.reasoning.lower()
            or "rate limited" in classification.reasoning.lower()
        )
    ):
        logger.error(
            "ai_service.llm_failure intent=%s reasoning=%s",
            classification.intent.value,
            classification.reasoning,
        )
        return {
            "status": "error",
            "message": "AI service is temporarily unavailable. Please try again in a moment.",
        }

    if classification.confidence < CONFIDENCE_THRESHOLD:
        logger.warning(
            "ai_service.low_confidence intent=%s confidence=%.2f",
            classification.intent.value,
            classification.confidence,
        )
        return {
            "status": "low_confidence",
            "intent": classification.intent.value,
            "confidence": classification.confidence,
            "threshold": CONFIDENCE_THRESHOLD,
            "message": "I'm not confident I understand. Please rephrase or use a clearer command.",
        }

    intent = classification.intent

    try:
        if intent == TelegramIntent.ADD_JOB:
            job_data = _extract_job_data(message, client, model)
            return {
                "status": "ready",
                "intent": "add_job",
                "data": job_data.model_dump(),
                "confidence": classification.confidence,
            }

        elif intent == TelegramIntent.ADD_NOTE:
            target_job = find_job_fuzzy(
                user, classification.target_company or "", classification.target_title
            )
            if not target_job:
                suggestions = _get_job_suggestions(
                    user, classification.target_company or ""
                )
                return {
                    "status": "job_not_found",
                    "intent": "add_note",
                    "target_company": classification.target_company,
                    "target_title": classification.target_title,
                    "suggestions": suggestions,
                    "message": f"Could not find a job matching '{classification.target_company}'. Please specify the company name more clearly.",
                }

            note_data = _extract_note_data(message, client, model)
            return {
                "status": "ready",
                "intent": "add_note",
                "job_id": str(target_job.id),
                "job_title": target_job.title,
                "job_company": target_job.company,
                "note_text": note_data.note_text,
                "confidence": classification.confidence,
            }

        elif intent == TelegramIntent.UPDATE_JOB:
            target_job = find_job_fuzzy(
                user, classification.target_company or "", classification.target_title
            )
            if not target_job:
                suggestions = _get_job_suggestions(
                    user, classification.target_company or ""
                )
                return {
                    "status": "job_not_found",
                    "intent": "update_job",
                    "target_company": classification.target_company,
                    "target_title": classification.target_title,
                    "suggestions": suggestions,
                    "message": f"Could not find a job matching '{classification.target_company}'. Please specify the company name more clearly.",
                }

            update_data = _extract_update_data(message, client, model)
            return {
                "status": "ready",
                "intent": "update_job",
                "job_id": str(target_job.id),
                "job_title": target_job.title,
                "job_company": target_job.company,
                "new_status": update_data.new_status.value
                if update_data.new_status
                else None,
                "note_text": update_data.note_text,
                "confidence": classification.confidence,
            }

        elif intent == TelegramIntent.QUERY:
            results = _execute_query(user, message)
            return {
                "status": "success",
                "intent": "query",
                "query_text": message,
                "count": len(results),
                "results": results,
                "confidence": classification.confidence,
            }

        elif intent == TelegramIntent.LIST_JOBS:
            results = _execute_query(user, "show all jobs")
            return {
                "status": "success",
                "intent": "list_jobs",
                "count": len(results),
                "results": results,
                "confidence": classification.confidence,
            }

        else:
            return {
                "status": "unknown",
                "intent": "unknown",
                "confidence": classification.confidence,
                "message": "I couldn't understand what you want to do. Try commands like 'add job', 'update status', or 'show my applications'.",
            }

    except Exception as e:
        logger.error("ai_service.parse_failed intent=%s error=%s", intent.value, e)
        return {
            "status": "error",
            "message": f"Failed to process command: {e}",
        }
