"""Test-suite bootstrap.

The deployment relies on a local .env for configuration; the test suite must
be self-contained so it passes on a fresh clone without any .env file.

pytest-django imports Django settings before any conftest module code runs,
so environment defaults cannot influence the imported settings — the AI
configuration is therefore overridden per-test via the ``settings`` fixture
(ai_service reads these at call time). The mocked LLM clients in the AI
tests never perform real network calls, so the dummy API key is safe.
"""

import os

# For code paths that read the environment directly at request time
# (e.g. the Telegram webhook gate on os.getenv("AI_ENABLED")).
os.environ.setdefault("AI_ENABLED", "true")

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _hermetic_test_settings(settings):
    """Configure the suite to run without a local .env file."""
    # AI layer (mocked in tests — no real API calls are made).
    settings.AI_ENABLED = True
    settings.AI_API_KEY = "test-key"
    settings.AI_PROVIDER = "openai"
    settings.AI_MODEL = "gpt-4o-mini"
    # Serve {% static %} without a collectstatic manifest: production uses
    # whitenoise's manifest storage, which raises
    # "Missing staticfiles manifest entry" when rendering templates unless
    # collectstatic has run. Tests never need hashed URLs.
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
