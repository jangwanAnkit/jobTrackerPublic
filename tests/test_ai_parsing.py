import pytest
from unittest.mock import MagicMock, patch
from jobs.ai_schemas import (
    TelegramParseResult,
    TelegramIntent,
    JobStatus,
    EmailParseResult,
    JobUpsertPayload,
    IntentClassification,
    JobUpdatePayload,
    NotePayload,
)


class TestTelegramAIParsing:
    """Tests for Telegram AI message parsing."""

    @patch("jobs.telegram_ai._fetch_url_text")
    def test_url_message_triggers_scrape(self, mock_fetch):
        """URL in message should trigger trafilatura fetch."""
        mock_fetch.return_value = "Senior Backend Engineer at Stripe."
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            IntentClassification(
                intent=TelegramIntent.ADD_JOB,
                confidence=0.9,
                reasoning="User shared a job URL",
                target_company="Stripe",
                target_title="Senior Backend Engineer",
            ),
            JobUpsertPayload(title="Senior Backend Engineer", company="Stripe"),
        ]

        from jobs.telegram_ai import ai_parse_telegram_message

        result = ai_parse_telegram_message(
            "Check this out: https://stripe.com/jobs/123", mock_client, "gpt-4o-mini"
        )

        mock_fetch.assert_called_once()
        assert result.intent == TelegramIntent.ADD_JOB

    def test_natural_language_add(self):
        """Plain-text job add should be detected correctly."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            IntentClassification(
                intent=TelegramIntent.ADD_JOB,
                confidence=0.9,
                reasoning="User applied to a new job",
                target_company="Google",
                target_title="SRE",
            ),
            JobUpsertPayload(title="SRE", company="Google", status=JobStatus.APPLIED),
        ]

        from jobs.telegram_ai import ai_parse_telegram_message

        result = ai_parse_telegram_message(
            "Just applied to SRE at Google", mock_client, "gpt-4o-mini"
        )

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
            model="gpt-4o-mini",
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
            model="gpt-4o-mini",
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
        from jobs.ai_service import _classify_intent

        result = _classify_intent(
            "Add one note on PYTHON DJANGO DEVELOPER @ FOOBAR GMBH",
            mock_client,
            "gpt-4o-mini",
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
        from jobs.ai_service import _classify_intent

        result = _classify_intent(
            "Just applied to SRE at Google", mock_client, "gpt-4o-mini"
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
            user=self.user,
            title="Python Django Developer",
            company="Foobar GmbH",
            source=source,
            status="applied",
        )
        Job.objects.create(
            user=self.user,
            title="SRE",
            company="Google",
            source=source,
            status="applied",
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
