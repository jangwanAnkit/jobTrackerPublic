import json
import logging
import os

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from jobs.llm_client import get_default_client
from jobs.telegram_ai import ai_parse_telegram_message
from jobs.telegram_query import handle_nlp_query
from jobs.ai_schemas import TelegramIntent
from jobs.models import Activity, ActivityType
from jobs.services import upsert_job
from jobs.telegram_parser import parse_telegram_message
from jobs.idempotency import (
    is_duplicate,
    get_cached_llm_result,
    cache_llm_result,
    is_reply_sent,
    mark_reply_sent,
)

logger = logging.getLogger(__name__)

User = get_user_model()


def _get_telegram_user():
    """Resolve the Django user for Telegram bot messages."""
    email = getattr(settings, "TELEGRAM_USER_EMAIL", "")
    if email:
        user = User.objects.filter(email=email).first()
        if user:
            return user
        logger.warning("telegram.user_not_found email=%s", email)
    # Fallback: user with lowest ID
    return User.objects.order_by("id").first()


def _send_telegram_reply(chat_id, text, parse_mode="MarkdownV2"):
    """Send a reply message via Telegram Bot API."""
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode

    try:
        resp = requests.post(url, json=payload, timeout=10)
        if not resp.ok:
            # Retry without parse_mode in case of formatting issues
            payload.pop("parse_mode", None)
            requests.post(url, json=payload, timeout=10)
    except requests.RequestException as e:
        logger.error("Failed to send Telegram reply: %s", e)


def _escape_md(text):
    """Escape special characters for MarkdownV2."""
    special = r"_*[]()~`>#+-=|{}.!"
    trans = str.maketrans({char: f"\\{char}" for char in special})
    return str(text).translate(trans)


def _route_freeform_message(text: str, user, chat_id: str, update_id: str = "") -> str:
    """Route non-slash-command messages through multi-stage AI pipeline.

    Uses LLM result caching: if this update_id was already processed by the AI
    (e.g., by another worker thanks to a Telegram retry), returns the cached
    result instead of making another expensive LLM call.
    """
    from jobs.services import find_job_fuzzy, add_note_to_job, update_job_status
    from jobs.ai_schemas import TelegramIntent

    logger.info("telegram.ai.parse_start text=%s user=%s", text[:100], user.email)

    if not os.getenv("AI_ENABLED", False) or not settings.AI_API_KEY:
        logger.warning("telegram.ai_disabled")
        return "🤖 AI not configured. Send /help for usage."

    # Check LLM result cache — prevents duplicate expensive AI calls on retry
    if update_id:
        cached = get_cached_llm_result(update_id)
        if cached is not None:
            logger.info("telegram.ai.cache_hit update_id=%s", update_id)
            return cached.get("reply", "🤖 AI not configured. Send /help for usage.")

    try:
        client = get_default_client()
        model = os.getenv("AI_MODEL", "gpt-4o-mini")
    except Exception as e:
        logger.error("telegram.ai.client_init_failed error=%s", e)
        return f"⚠️ AI unavailable: {e}"

    try:
        result = ai_parse_telegram_message(text, client, model, chat_id=chat_id)
        logger.info(
            "telegram.ai.parsed intent=%s confidence=%.2f",
            result.intent.value,
            result.confidence,
        )
    except Exception as e:
        logger.error("telegram.ai.parse_failed error=%s", e)
        return f"⚠️ AI parsing failed: {e}"

    # ADD_JOB
    if result.intent == TelegramIntent.ADD_JOB and result.job_data:
        payload = result.job_data
        if not payload.title or not payload.company:
            logger.warning(
                "telegram.ai.add_job_missing_fields title=%s company=%s",
                payload.title,
                payload.company,
            )
            return "⚠️ Could not add job. Title and company required."

        logger.info(
            "telegram.ai.add_job title=%s company=%s status=%s",
            payload.title,
            payload.company,
            payload.status.value,
        )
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
            reply = f"✅ {action}: {job.title} @ {job.company}\nStatus: `{job.status}` | Source: `{job.source}`"
        else:
            reply = "⚠️ Could not add job. Title and company required."

        # Cache the reply for this update_id
        if update_id:
            cache_llm_result(update_id, {"reply": reply})

        return reply

    # ADD_NOTE
    elif result.intent == TelegramIntent.ADD_NOTE and result.note_data:
        target_company = result.target_company
        if not target_company:
            return (
                "⚠️ Could not determine which job to add a note to. "
                "Please mention the company name."
            )
        target_title = result.target_title
        job = find_job_fuzzy(user, company=target_company, title=target_title)
        if not job:
            return (
                "⚠️ Could not find a matching job application. "
                "Please check the company name and try again."
            )
        note_text = result.note_data.note_text
        add_note_to_job(
            job, note_text, activity_type=ActivityType.TELEGRAM, prefix="Telegram AI: "
        )
        reply = f"📝 Note added to *{job.title} @ {job.company}*:\n_{note_text[:200]}_"

        if update_id:
            cache_llm_result(update_id, {"reply": reply})

        return reply

    # UPDATE_JOB
    elif result.intent == TelegramIntent.UPDATE_JOB and result.update_data:
        payload = result.update_data
        target_company = result.target_company
        if not target_company:
            return "⚠️ Could not determine which job to update. Please mention the company name."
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
        reply = "\n".join(parts)

        if update_id:
            cache_llm_result(update_id, {"reply": reply})

        return reply

    # QUERY / LIST_JOBS
    elif (
        result.intent in (TelegramIntent.QUERY, TelegramIntent.LIST_JOBS)
        and result.query_text
    ):
        logger.info("telegram.ai.query text=%s", result.query_text[:100])
        reply = handle_nlp_query(result.query_text, user, client, model)

        if update_id:
            cache_llm_result(update_id, {"reply": reply})

        return reply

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

    # ADD_JOB
    if result.intent == TelegramIntent.ADD_JOB and result.job_data:
        payload = result.job_data
        if not payload.title or not payload.company:
            logger.warning(
                "telegram.ai.add_job_missing_fields title=%s company=%s",
                payload.title,
                payload.company,
            )
            return "⚠️ Could not add job. Title and company required."

        logger.info(
            "telegram.ai.add_job title=%s company=%s status=%s",
            payload.title,
            payload.company,
            payload.status.value,
        )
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
        target_company = result.target_company
        if not target_company:
            return (
                "⚠️ Could not determine which job to add a note to. "
                "Please mention the company name."
            )
        target_title = result.target_title
        job = find_job_fuzzy(user, company=target_company, title=target_title)
        if not job:
            return (
                "⚠️ Could not find a matching job application. "
                "Please check the company name and try again."
            )
        note_text = result.note_data.note_text
        add_note_to_job(
            job, note_text, activity_type=ActivityType.TELEGRAM, prefix="Telegram AI: "
        )
        return f"📝 Note added to *{job.title} @ {job.company}*:\n_{note_text[:200]}_"

    # UPDATE_JOB
    elif result.intent == TelegramIntent.UPDATE_JOB and result.update_data:
        payload = result.update_data
        target_company = result.target_company
        if not target_company:
            return "⚠️ Could not determine which job to update. Please mention the company name."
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
    elif (
        result.intent in (TelegramIntent.QUERY, TelegramIntent.LIST_JOBS)
        and result.query_text
    ):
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


@csrf_exempt
@require_POST
def telegram_webhook(request):
    """
    Receive and process Telegram webhook updates.

    Security:
    1. Validates X-Telegram-Bot-Api-Secret-Token header
    2. Only processes messages from configured TELEGRAM_CHAT_ID
    """
    try:
        # Validate secret token
        webhook_secret = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")
        received_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")

        if not webhook_secret or received_secret != webhook_secret:
            logger.warning("Telegram webhook: invalid secret token")
            return HttpResponse(status=403)

        # Parse the update
        try:
            update = json.loads(request.body)
        except json.JSONDecodeError:
            logger.warning("Telegram webhook: invalid JSON body")
            return JsonResponse({"ok": False}, status=400)

        # Idempotency check: skip duplicate updates
        update_id = update.get("update_id")
        if update_id and is_duplicate(str(update_id)):
            logger.info("telegram.duplicate_skipped update_id=%s", update_id)
            return JsonResponse({"ok": True})

        # Extract message
        message = update.get("message")
        if not message:
            return JsonResponse({"ok": True})

        chat_id = str(message.get("chat", {}).get("id", ""))
        allowed_chat_id = str(getattr(settings, "TELEGRAM_CHAT_ID", ""))

        if not allowed_chat_id or chat_id != allowed_chat_id:
            logger.warning("Telegram webhook: unauthorized chat_id=%s", chat_id)
            return JsonResponse({"ok": True})  # 200 to prevent Telegram retries

        text = message.get("text", "")
        if not text:
            _send_telegram_reply(
                chat_id,
                _escape_md("Only text messages are supported. Send /help for usage."),
            )
            return JsonResponse({"ok": True})

        # Parse the message
        result = parse_telegram_message(text)
        mode = result["mode"]

        logger.info("telegram.message mode=%s text=%s", mode, text[:100])

        # Handle help
        if mode == "help":
            _send_telegram_reply(chat_id, result["message"])
            return JsonResponse({"ok": True})

        # Handle list
        if mode == "list":
            user = _get_telegram_user()
            if not user:
                logger.error("telegram.no_user_found")
                _send_telegram_reply(
                    chat_id, _escape_md("Error: no user configured for Telegram bot")
                )
                return JsonResponse({"ok": True})

            jobs = user.jobs.exclude(
                status__in=["rejected", "ghosted", "archived"]
            ).order_by("-updated_at")[:15]
            if not jobs:
                _send_telegram_reply(
                    chat_id, _escape_md("📋 You have no active job applications.")
                )
            else:
                lines = ["📋 *Active Applications*\n"]
                status_emoji_map = {
                    "saved": "⭐",
                    "applied": "📤",
                    "assessment": "📝",
                    "interview": "🗓️",
                    "offer": "🎉",
                }
                for j in jobs:
                    status_emoji = status_emoji_map.get(j.status, "•")
                    lines.append(
                        f"{status_emoji} *{j.title}* @ {j.company}\n"
                        f"   Status: `{j.status}` | Updated: {j.updated_at.strftime('%d %b')}"
                    )
                _send_telegram_reply(chat_id, _escape_md("\n".join(lines)))
            return JsonResponse({"ok": True})

        # Handle errors
        if mode == "error":
            logger.info("telegram.parsing_error message=%s", result["message"])
            error_msg = f"✗ {result['message']}"
            _send_telegram_reply(chat_id, _escape_md(error_msg))
            return JsonResponse({"ok": True})

        # Resolve user for this Telegram bot (needed for both structured & freeform)
        user = _get_telegram_user()
        if not user:
            logger.error("telegram.no_user_found")
            _send_telegram_reply(
                chat_id,
                _escape_md("Error: no user configured for Telegram bot"),
            )
            return JsonResponse({"ok": True})

        # Handle freeform messages with AI
        if mode == "freeform":
            logger.info(
                "telegram.ai_route_freeform text=%s user=%s", text[:100], user.email
            )
            reply = _route_freeform_message(
                text, user, chat_id, update_id=str(update_id)
            )

            # Prevent duplicate Telegram replies on retry
            if update_id and not is_reply_sent(str(update_id)):
                _send_telegram_reply(chat_id, _escape_md(reply))
                mark_reply_sent(str(update_id))
            else:
                logger.info("telegram.reply_already_sent update_id=%s", update_id)

            return JsonResponse({"ok": True})

        # Upsert the job
        parsed_data = result["data"]
        job, created = upsert_job(
            parsed_data,
            user=user,
            activity_type=ActivityType.TELEGRAM,
            activity_prefix="Telegram: ",
        )

        if job is None:
            _send_telegram_reply(
                chat_id,
                _escape_md('✗ Error: "title" and "company" are required'),
            )
            return JsonResponse({"ok": True})

        # Send confirmation
        if created:
            source_name = parsed_data.get("source", "telegram")
            reply = (
                f"✓ Added: {job.title} @ {job.company} [{job.status}] ({source_name})"
            )
        else:
            reply = f"↻ Updated: {job.title} @ {job.company} — status: {job.status}"

        _send_telegram_reply(chat_id, _escape_md(reply))
        logger.info(
            "telegram.job_%s title=%s company=%s status=%s",
            "created" if created else "updated",
            job.title,
            job.company,
            job.status,
        )

        return JsonResponse({"ok": True})

    except Exception:
        logger.exception("Telegram webhook: unhandled exception")
        return JsonResponse({"ok": False, "error": "Internal error"}, status=500)
