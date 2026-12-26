"""Tests for the shared AI service layer."""

import pytest
from unittest.mock import MagicMock, patch

from jobs.ai_schemas import (
    IntentClassification,
    TelegramIntent,
    JobUpsertPayload,
    NotePayload,
    JobUpdatePayload,
    JobStatus,
)


class TestAIService:
    """Tests for ai_service.py functions."""

    @pytest.fixture(autouse=True)
    def setup_db(self, db):
        from django.contrib.auth.models import User
        from jobs.models import Source, Job

        self.user = User.objects.create_user("testuser", password="test123")
        self.source = Source.objects.create(name="linkedin")
        self.job = Job.objects.create(
            user=self.user,
            title="Python Django Developer",
            company="Foobar GmbH",
            source=self.source,
            status="applied",
        )
        self.job2 = Job.objects.create(
            user=self.user,
            title="SRE",
            company="Google",
            source=self.source,
            status="interview",
        )

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_add_job_intent(self, mock_get_client):
        """parse_command should return correct status for add_job intent."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            IntentClassification(
                intent=TelegramIntent.ADD_JOB,
                confidence=0.9,
                reasoning="User reporting a new application",
                target_company="Stripe",
                target_title="Backend Engineer",
            ),
            JobUpsertPayload(
                title="Backend Engineer",
                company="Stripe",
                status=JobStatus.APPLIED,
                source="linkedin",
            ),
        ]
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command

        result = parse_command("Just applied to Backend Engineer at Stripe", self.user)

        assert result["status"] == "ready"
        assert result["intent"] == "add_job"
        assert result["data"]["title"] == "Backend Engineer"
        assert result["data"]["company"] == "Stripe"

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_low_confidence(self, mock_get_client):
        """parse_command should return low_confidence status when confidence < 0.5."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = IntentClassification(
            intent=TelegramIntent.ADD_JOB,
            confidence=0.3,
            reasoning="Unclear message",
            target_company=None,
            target_title=None,
        )
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command, CONFIDENCE_THRESHOLD

        result = parse_command("Something ambiguous", self.user)

        assert result["status"] == "low_confidence"
        assert result["confidence"] == 0.3
        assert result["threshold"] == CONFIDENCE_THRESHOLD

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_job_not_found_with_suggestions(self, mock_get_client):
        """parse_command should return job_not_found with suggestions when job lookup fails."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            IntentClassification(
                intent=TelegramIntent.ADD_NOTE,
                confidence=0.85,
                reasoning="User wants to add a note",
                target_company="Fobar Tech",
                target_title="Developer",
            ),
            NotePayload(note_text="Had a great phone screen today"),
        ]
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command

        result = parse_command(
            "Add note to Fobar Tech: Had a great phone screen today", self.user
        )

        assert result["status"] == "job_not_found"
        assert result["target_company"] == "Fobar Tech"
        assert result["target_title"] == "Developer"
        assert "suggestions" in result
        assert isinstance(result["suggestions"], list)

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_add_note_intent(self, mock_get_client):
        """parse_command should handle add_note intent correctly."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            IntentClassification(
                intent=TelegramIntent.ADD_NOTE,
                confidence=0.88,
                reasoning="User wants to add a note to existing job",
                target_company="Foobar GmbH",
                target_title="Python Django Developer",
            ),
            NotePayload(note_text="Recruiter said next steps in 2 weeks"),
        ]
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command

        result = parse_command(
            "Add note to Foobar: Recruiter said next steps in 2 weeks", self.user
        )

        assert result["status"] == "ready"
        assert result["intent"] == "add_note"
        assert result["job_id"] == str(self.job.id)
        assert result["note_text"] == "Recruiter said next steps in 2 weeks"

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_update_job_intent(self, mock_get_client):
        """parse_command should handle update_job intent correctly."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            IntentClassification(
                intent=TelegramIntent.UPDATE_JOB,
                confidence=0.92,
                reasoning="User reporting status change",
                target_company="Google",
                target_title="SRE",
            ),
            JobUpdatePayload(
                new_status=JobStatus.OFFER, note_text="Received offer email"
            ),
        ]
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command

        result = parse_command("Got an offer from Google!", self.user)

        assert result["status"] == "ready"
        assert result["intent"] == "update_job"
        assert result["job_id"] == str(self.job2.id)
        assert result["new_status"] == "offer"
        assert result["note_text"] == "Received offer email"

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_query_intent(self, mock_get_client):
        """parse_command should handle query intent correctly."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            IntentClassification(
                intent=TelegramIntent.QUERY,
                confidence=0.85,
                reasoning="User asking about applications",
                target_company=None,
                target_title=None,
            ),
        ]
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command

        result = parse_command("Show me all interview stage applications", self.user)

        assert result["status"] == "success"
        assert result["intent"] == "query"
        assert "results" in result
        assert len(result["results"]) >= 1

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_list_jobs_intent(self, mock_get_client):
        """parse_command should handle list_jobs intent correctly."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = IntentClassification(
            intent=TelegramIntent.LIST_JOBS,
            confidence=0.9,
            reasoning="User wants to see all applications",
            target_company=None,
            target_title=None,
        )
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command

        result = parse_command("List all my jobs", self.user)

        assert result["status"] == "success"
        assert result["intent"] == "list_jobs"
        assert "results" in result
        assert len(result["results"]) == 2

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_unknown_intent(self, mock_get_client):
        """parse_command should handle unknown intent with sufficient confidence."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = IntentClassification(
            intent=TelegramIntent.UNKNOWN,
            confidence=0.6,
            reasoning="Cannot determine intent",
            target_company=None,
            target_title=None,
        )
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command

        result = parse_command("random gibberish xyz", self.user)

        assert result["status"] == "unknown"
        assert result["intent"] == "unknown"

    def test_parse_command_ai_disabled(self):
        """parse_command should return error when AI is disabled."""
        from jobs.ai_service import parse_command

        with patch("jobs.ai_service.settings") as mock_settings:
            mock_settings.AI_ENABLED = False
            result = parse_command("Any message", self.user)

        assert result["status"] == "error"
        assert "AI is not enabled" in result["message"]

    @patch("jobs.ai_service.get_default_client")
    def test_parse_command_job_not_found(self, mock_get_client):
        """parse_command should return job_not_found when target job doesn't exist."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            IntentClassification(
                intent=TelegramIntent.ADD_NOTE,
                confidence=0.85,
                reasoning="User wants to add a note",
                target_company="Nonexistent Corp",
                target_title="Unknown Role",
            ),
            NotePayload(note_text="Some note text"),
        ]
        mock_get_client.return_value = mock_client

        from jobs.ai_service import parse_command

        result = parse_command("Add note to Nonexistent Corp: some text", self.user)

        assert result["status"] == "job_not_found"
        assert "Nonexistent Corp" in result["target_company"]
        assert "suggestions" in result


class TestGetJobSuggestions:
    """Tests for _get_job_suggestions function."""

    @pytest.fixture(autouse=True)
    def setup_db(self, db):
        from django.contrib.auth.models import User
        from jobs.models import Source, Job

        self.user = User.objects.create_user("testuser2", password="test123")
        self.source = Source.objects.create(name="linkedin")
        self.job1 = Job.objects.create(
            user=self.user,
            title="Python Django Developer",
            company="Foobar GmbH",
            source=self.source,
            status="applied",
        )
        self.job2 = Job.objects.create(
            user=self.user,
            title="Senior Backend Engineer",
            company="Stripe",
            source=self.source,
            status="interview",
        )

    def test_get_job_suggestions_exact_match(self):
        """Should return exact match with high score."""
        from jobs.ai_service import _get_job_suggestions

        suggestions = _get_job_suggestions(self.user, "Foobar GmbH")

        assert len(suggestions) >= 1
        assert any(s["company"] == "Foobar GmbH" for s in suggestions)

    def test_get_job_suggestions_partial_match(self):
        """Should return partial matches above threshold."""
        from jobs.ai_service import _get_job_suggestions

        suggestions = _get_job_suggestions(self.user, "Foobar")

        assert len(suggestions) >= 1
        assert any("Foobar" in s["company"] for s in suggestions)

    def test_get_job_suggestions_no_match(self):
        """Should return empty list when no good matches."""
        from jobs.ai_service import _get_job_suggestions

        suggestions = _get_job_suggestions(self.user, "Totally Random Corp XYZ")

        assert suggestions == []


class TestExecuteQuery:
    """Tests for _execute_query function."""

    @pytest.fixture(autouse=True)
    def setup_db(self, db):
        from django.contrib.auth.models import User
        from jobs.models import Source, Job

        self.user = User.objects.create_user("testuser3", password="test123")
        self.source = Source.objects.create(name="linkedin")
        self.job1 = Job.objects.create(
            user=self.user,
            title="Python Developer",
            company="Google",
            source=self.source,
            status="interview",
        )
        self.job2 = Job.objects.create(
            user=self.user,
            title="Backend Engineer",
            company="Stripe",
            source=self.source,
            status="offer",
        )
        self.job3 = Job.objects.create(
            user=self.user,
            title="Frontend Developer",
            company="Meta",
            source=self.source,
            status="rejected",
        )

    def test_execute_query_by_status(self):
        """Should filter jobs by status keyword."""
        from jobs.ai_service import _execute_query

        results = _execute_query(self.user, "show interview status jobs")

        assert len(results) == 1
        assert results[0]["company"] == "Google"

    def test_execute_query_by_company(self):
        """Should filter jobs by company name."""
        from jobs.ai_service import _execute_query

        results = _execute_query(self.user, "jobs at stripe")

        assert len(results) == 1
        assert results[0]["company"] == "Stripe"

    def test_execute_query_all_jobs(self):
        """Should return all jobs for generic query."""
        from jobs.ai_service import _execute_query

        results = _execute_query(self.user, "show all my applications")

        assert len(results) == 3

    def test_execute_query_rejected_jobs(self):
        """Should filter rejected jobs."""
        from jobs.ai_service import _execute_query

        results = _execute_query(self.user, "show rejected applications")

        assert len(results) == 1
        assert results[0]["company"] == "Meta"
