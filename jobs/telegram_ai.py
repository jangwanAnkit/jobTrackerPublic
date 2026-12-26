import logging
import re
import threading
import time
from typing import Optional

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
    CONFIDENCE_THRESHOLD,
)

logger = logging.getLogger(__name__)

URL_PATTERN = re.compile(r"https?://\S+")

_chat_history: dict[str, list[tuple[str, str, float]]] = {}
_chat_history_lock = threading.Lock()
_chat_history_ttl = 3600
_chat_history_cleanup_interval = 100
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
    # Add message to conversation history (Telegram-specific)
    if chat_id:
        _add_to_history(chat_id, "user", message_text)
        global _message_count
        _message_count += 1
        if _message_count >= _chat_history_cleanup_interval:
            _message_count = 0
            _cleanup_old_histories()

    # Fetch URL content if present (Telegram-specific)
    url_match = URL_PATTERN.search(message_text)
    page_text = None
    if url_match:
        page_text = _fetch_url_text(url_match.group(0))

    # Build context with history + URL content (Telegram-specific)
    history_context = _get_context(chat_id)
    context = message_text

    if history_context:
        context = f"{history_context}\n\nCurrent message: {message_text}"

    if page_text:
        url = url_match.group(0) if url_match else ""
        url_context = (
            f"The user sent this URL: {url}\n\n"
            f"Page content:\n{page_text}\n\n"
            f"User's message: {message_text}"
        )
        if history_context:
            context = f"{history_context}\n\n{url_context}"
        else:
            context = url_context

    # Stage 1: Classify intent using shared function
    try:
        classification = _classify_intent(context, instructor_client, model)
    except Exception as e:
        logger.error("telegram.ai.stage1_classify_failed error=%s", e)
        return TelegramParseResult(
            intent=TelegramIntent.UNKNOWN,
            confidence=0.0,
        )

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

    # Stage 3: Data extraction using shared functions
    try:
        if intent == TelegramIntent.ADD_JOB:
            # Include page_text in context if available
            job_context = message_text
            if page_text:
                url = url_match.group(0) if url_match else ""
                job_context = f"URL: {url}\nPage content:\n{page_text}\n\nUser's message: {message_text}"
            job_data = _extract_job_data(job_context, instructor_client, model)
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
                "telegram.ai.stage3_extract_update status=%s", update_data.new_status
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
