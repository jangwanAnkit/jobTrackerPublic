"""Idempotency and LLM result caching for Telegram webhook.

Three-tier deduplication:
1. Redis SET NX — fast, atomic, expires automatically (primary)
2. Django DB ProcessedUpdate — durable fallback when Redis is down
3. LLM result cache in Redis — prevents expensive re-calls on retry

Key design decisions:
- Redis is primary cache (fast, atomic NX)
- DB is fallback (durable, survives Redis outages)
- LLM results cached by update_id (prevents duplicate AI calls)
- TTL of 3600s (1 hour) covers Telegram's retry window
- Graceful degradation: if both Redis and DB fail, log warning and proceed
"""

import json
import logging
import os
from datetime import timedelta
from uuid import uuid4

from django.db import IntegrityError
from django.utils import timezone

try:
    import redis as redis_lib
except ImportError:
    redis_lib = None

logger = logging.getLogger(__name__)

# --- Constants ---
IDEMPOTENCY_TTL = 3600  # 1 hour — covers Telegram's retry window
LLM_CACHE_TTL = 1800  # 30 min — LLM results expire faster

# --- Redis client (lazy, thread-safe) ---
_redis_client = None


def get_redis_client():
    """Get or create Redis client. Returns None if Redis unavailable."""
    global _redis_client
    if _redis_client is not None:
        try:
            _redis_client.ping()
            return _redis_client
        except Exception:
            _redis_client = None

    if redis_lib is None:
        logger.warning("idempotency.redis_not_installed")
        return None

    from django.conf import settings

    redis_url = getattr(
        settings, "REDIS_URL", os.getenv("REDIS_URL", "redis://redis:6379/0")
    )
    try:
        _redis_client = redis_lib.from_url(redis_url, decode_responses=True)
        _redis_client.ping()
        logger.info("idempotency.redis_connected url=%s", redis_url)
        return _redis_client
    except Exception as e:
        logger.warning("idempotency.redis_unavailable error=%s", e)
        _redis_client = None
        return None


# --- ProcessedUpdate DB model (imported lazily to avoid circular imports) ---


def _get_processed_update_model():
    """Lazy import to avoid circular import issues with Django ORM."""
    from jobs.models import ProcessedUpdate

    return ProcessedUpdate


# --- Idempotency check ---


def is_duplicate(update_id: str, ttl_seconds: int = IDEMPOTENCY_TTL) -> bool:
    """
    Check if an update_id has been processed before.

    Uses Redis (primary) with DB fallback (secondary).
    Returns True if duplicate — caller should skip processing.

    Args:
        update_id: Unique identifier (e.g., Telegram update_id)
        ttl_seconds: How long to remember this ID (default 1 hour)

    Returns:
        True if this update was already processed
    """
    if not update_id:
        return False

    # Tier 1: Redis (fast, atomic)
    client = get_redis_client()
    if client is not None:
        key = f"telegram:processed:{update_id}"
        was_set = client.set(key, "1", nx=True, ex=ttl_seconds)
        if was_set is None:
            # Key already exists — duplicate
            logger.info("idempotency.duplicate_redis update_id=%s", update_id)
            return True
        # Key was set — first time seeing this update
        logger.debug("idempotency.new_update_redis update_id=%s", update_id)
        return False

    # Tier 2: DB fallback (durable, no TTL needed — has auto-cleanup)
    try:
        ProcessedUpdate = _get_processed_update_model()
        _, created = ProcessedUpdate.objects.get_or_create(
            update_id=update_id,
            defaults={"source": "telegram"},
        )
        if not created:
            logger.info("idempotency.duplicate_db update_id=%s", update_id)
            return True
        logger.debug("idempotency.new_update_db update_id=%s", update_id)
        return False
    except Exception as e:
        logger.warning(
            "idempotency.db_fallback_failed update_id=%s error=%s", update_id, e
        )
        # Both Redis and DB failed — proceed without dedup (accept duplicate risk)
        return False


# --- LLM result caching ---


def get_cached_llm_result(update_id: str) -> dict | None:
    """
    Retrieve cached LLM result for a given update_id from Redis.

    Returns:
        The cached result dict, or None if no cache exists.
    """
    if not update_id:
        return None

    client = get_redis_client()
    if client is None:
        return None

    key = f"telegram:llm_result:{update_id}"
    try:
        cached = client.get(key)
        if cached:
            logger.info("idempotency.llm_cache_hit update_id=%s", update_id)
            return json.loads(cached)
    except (json.JSONDecodeError, Exception) as e:
        logger.warning(
            "idempotency.llm_cache_read_error update_id=%s error=%s", update_id, e
        )

    return None


def cache_llm_result(
    update_id: str, result: dict, ttl_seconds: int = LLM_CACHE_TTL
) -> bool:
    """
    Cache LLM result in Redis for a given update_id.

    Args:
        update_id: The Telegram update_id
        result: The parsed result dict to cache
        ttl_seconds: Cache TTL (default 30 min)

    Returns:
        True if cached successfully, False otherwise
    """
    if not update_id or not result:
        return False

    client = get_redis_client()
    if client is None:
        return False

    key = f"telegram:llm_result:{update_id}"
    try:
        client.set(key, json.dumps(result), ex=ttl_seconds)
        logger.debug("idempotency.llm_cached update_id=%s", update_id)
        return True
    except Exception as e:
        logger.warning(
            "idempotency.llm_cache_write_error update_id=%s error=%s", update_id, e
        )
        return False


# --- Reply sent tracking (prevents duplicate Telegram replies) ---


def is_reply_sent(update_id: str) -> bool:
    """Check if a Telegram reply was already sent for this update_id."""
    if not update_id:
        return False

    client = get_redis_client()
    if client is None:
        return False

    key = f"telegram:reply_sent:{update_id}"
    return client.exists(key) > 0


def mark_reply_sent(update_id: str, ttl_seconds: int = IDEMPOTENCY_TTL) -> None:
    """Mark that a Telegram reply was sent for this update_id."""
    if not update_id:
        return

    client = get_redis_client()
    if client is None:
        return

    key = f"telegram:reply_sent:{update_id}"
    try:
        client.set(key, "1", ex=ttl_seconds)
    except Exception as e:
        logger.warning(
            "idempotency.reply_sent_mark_error update_id=%s error=%s", update_id, e
        )


# --- Cleanup (for cron job or management command) ---


def cleanup_processed_updates(max_age_hours: int = 24):
    """
    Remove old ProcessedUpdate records from DB.
    Call this periodically via management command or cron.
    """
    ProcessedUpdate = _get_processed_update_model()
    cutoff = timezone.now() - timedelta(hours=max_age_hours)
    deleted, _ = ProcessedUpdate.objects.filter(created_at__lt=cutoff).delete()
    logger.info("idempotency.cleanup deleted=%d", deleted)
    return deleted
