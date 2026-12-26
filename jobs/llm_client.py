import logging
import openai
import instructor
from instructor import Mode
from typing import Optional

logger = logging.getLogger(__name__)

PROVIDER_CONFIGS = {
    "cerebras": {"base_url": "https://api.cerebras.ai/v1", "mode": Mode.MD_JSON},
    "nvidia": {"base_url": "https://integrate.api.nvidia.ai/v1", "mode": Mode.MD_JSON},
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "mode": Mode.JSON_SCHEMA,
    },
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "mode": Mode.TOOLS},
    "openai": {"base_url": None, "mode": Mode.TOOLS},
}

DEFAULT_TIMEOUT = 30
DEFAULT_MAX_RETRIES = 1


def get_instructor_client(provider: str, api_key: str, timeout: Optional[int] = None):
    """
    Factory function to create an instructor-patched OpenAI client.

    Args:
        provider: One of "openai", "cerebras", "nvidia", "openrouter", "gemini"
        api_key: API key for the provider
        timeout: Request timeout in seconds (default: 30)

    Returns:
        instructor-patched client for structured output
    """
    if not api_key:
        raise ValueError("API key is required")

    timeout = timeout or DEFAULT_TIMEOUT
    provider_config = PROVIDER_CONFIGS.get(provider, {})
    base_url = provider_config.get("base_url")
    mode = provider_config.get("mode", Mode.TOOLS)

    raw_client = openai.OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=timeout,
        max_retries=DEFAULT_MAX_RETRIES,
    )
    return instructor.from_openai(raw_client, mode=mode)


def get_default_client():
    """Get instructor client from Django settings."""
    from django.conf import settings

    timeout = getattr(settings, "AI_TIMEOUT", DEFAULT_TIMEOUT)
    return get_instructor_client(
        settings.AI_PROVIDER, settings.AI_API_KEY, timeout=timeout
    )
    return instructor.from_openai(raw_client)


def get_default_client():
    """Get instructor client from Django settings."""
    from django.conf import settings

    timeout = getattr(settings, "AI_TIMEOUT", DEFAULT_TIMEOUT)
    return get_instructor_client(
        settings.AI_PROVIDER, settings.AI_API_KEY, timeout=timeout
    )
