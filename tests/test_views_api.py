"""Tests for AI command API endpoints."""

import pytest
from unittest.mock import MagicMock, patch
from django.test import TestCase
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from jobs.ai_schemas import (
    IntentClassification,
    TelegramIntent,
    JobUpsertPayload,
    NotePayload,
    JobUpdatePayload,
    JobStatus,
)
from jobs.models import Job, Source


class TestAICommandAPI(TestCase):
    """Tests for /api/ai/command/ endpoint."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        self.client = APIClient()
        self.client.login(username="testuser", password="testpass123")

    @patch("jobs.views_api.parse_command")
    def test_unauthenticated_request_rejected(self, mock_parse_command):
        """Unauthenticated requests should return 403."""
        self.client.logout()
        response = self.client.post("/api/ai/command/", {"message": "Test message"})
        self.assertEqual(response.status_code, 403)

    @patch("jobs.views_api.parse_command")
    def test_authenticated_request_returns_parsed_result(self, mock_parse_command):
        """Authenticated request should return parsed result."""
        mock_parse_command.return_value = {
            "status": "ready",
            "intent": "add_job",
            "data": {
                "title": "Backend Engineer",
                "company": "Google",
                "status": "applied",
                "source": "web",
            },
            "confidence": 0.95,
        }

        response = self.client.post(
            "/api/ai/command/",
            {"message": "Applied to Backend Engineer at Google"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["intent"], "add_job")
        self.assertEqual(data["data"]["title"], "Backend Engineer")
        self.assertEqual(data["data"]["company"], "Google")
        mock_parse_command.assert_called_once()

    @patch("jobs.views_api.parse_command")
    def test_missing_message_returns_error(self, mock_parse_command):
        """Request without message should return 400."""
        response = self.client.post("/api/ai/command/", {}, format="json")
        self.assertEqual(response.status_code, 400)


class TestAIExecuteAPI(TestCase):
    """Tests for /api/ai/execute/ endpoint."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        self.client = APIClient()
        self.client.login(username="testuser", password="testpass123")
        self.source = Source.objects.create(name="linkedin")

    @patch("jobs.views_api.parse_command")
    def test_unauthenticated_execute_rejected(self, mock_parse_command):
        """Unauthenticated execute requests should return 403."""
        self.client.logout()
        response = self.client.post(
            "/api/ai/execute/",
            {"intent": "add_job", "data": {"title": "SDE", "company": "Google"}},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    @patch("jobs.views_api.services.upsert_job")
    def test_ai_execute_creates_job(self, mock_upsert_job):
        """ai_execute should create job correctly with add_job intent."""
        mock_job = MagicMock()
        mock_job.id = "123e4567-e89b-12d3-a456-426614174000"
        mock_job.title = "Backend Engineer"
        mock_job.company = "Google"
        mock_job.status = "applied"
        mock_job.source.name = "web"
        mock_upsert_job.return_value = (mock_job, True)

        response = self.client.post(
            "/api/ai/execute/",
            {
                "intent": "add_job",
                "data": {
                    "title": "Backend Engineer",
                    "company": "Google",
                    "status": "applied",
                    "source": "web",
                },
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["action"], "add_job")
        self.assertEqual(data["job_id"], str(mock_job.id))
        mock_upsert_job.assert_called_once()

    @patch("jobs.views_api.services.add_note_to_job")
    def test_ai_execute_adds_note(self, mock_add_note):
        """ai_execute should add note correctly with add_note intent."""
        job = Job.objects.create(
            user=self.user,
            title="SDE",
            company="Google",
            source=self.source,
            status="applied",
        )
        mock_add_note.return_value = job

        response = self.client.post(
            "/api/ai/execute/",
            {
                "intent": "add_note",
                "job_id": str(job.id),
                "data": {"note_text": "Had a great phone screen today"},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["action"], "add_note")
        mock_add_note.assert_called_once()

    @patch("jobs.views_api.services.update_job_status")
    def test_ai_execute_updates_job(self, mock_update_job):
        """ai_execute should update job status correctly with update_job intent."""
        job = Job.objects.create(
            user=self.user,
            title="SDE",
            company="Google",
            source=self.source,
            status="applied",
        )
        mock_update_job.return_value = job

        response = self.client.post(
            "/api/ai/execute/",
            {
                "intent": "update_job",
                "job_id": str(job.id),
                "data": {
                    "new_status": "interview",
                    "note_text": "Got interview invite",
                },
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["action"], "update_job")
        mock_update_job.assert_called_once()

    def test_ai_execute_missing_intent_returns_error(self):
        """Request without intent should return 400."""
        response = self.client.post(
            "/api/ai/execute/",
            {"data": {"title": "SDE", "company": "Google"}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_ai_execute_invalid_intent_returns_error(self):
        """Request with invalid intent should return 400."""
        response = self.client.post(
            "/api/ai/execute/",
            {"intent": "invalid_intent", "data": {}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_ai_execute_add_note_missing_job_id(self):
        """add_note without job_id should return 400."""
        response = self.client.post(
            "/api/ai/execute/",
            {
                "intent": "add_note",
                "data": {"note_text": "Some note"},
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_ai_execute_update_job_missing_job_id(self):
        """update_job without job_id should return 400."""
        response = self.client.post(
            "/api/ai/execute/",
            {
                "intent": "update_job",
                "data": {"new_status": "interview"},
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    @patch("jobs.views_api.services.upsert_job")
    def test_ai_execute_job_creation_fails(self, mock_upsert_job):
        """When job creation fails, should return error."""
        mock_upsert_job.return_value = (None, False)

        response = self.client.post(
            "/api/ai/execute/",
            {
                "intent": "add_job",
                "data": {
                    "title": "",
                    "company": "Google",
                },
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertEqual(data["status"], "error")
