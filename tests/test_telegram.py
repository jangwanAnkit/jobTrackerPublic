import json
from unittest.mock import patch, MagicMock

from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory
from jobs.models import Job, Source, Activity, ActivityType
from jobs.telegram_parser import parse_telegram_message
from jobs.telegram_views import telegram_webhook


class TestTelegramParser(TestCase):
    """Tests for telegram_parser.parse_telegram_message()"""

    def setUp(self):
        Source.objects.create(name="wellfound")
        Source.objects.create(name="linkedin")
        Source.objects.create(name="telegram")
        Source.objects.create(name="email")

    # --- JSON mode ---

    def test_parse_valid_json(self):
        text = '{"title": "SDE", "company": "Google", "source": "linkedin", "status": "applied"}'
        result = parse_telegram_message(text)
        self.assertEqual(result["mode"], "json")
        self.assertEqual(result["data"]["title"], "SDE")
        self.assertEqual(result["data"]["company"], "Google")
        self.assertEqual(result["data"]["source"], "linkedin")
        self.assertEqual(result["data"]["status"], "applied")

    def test_parse_json_minimal_fields(self):
        text = '{"title": "Backend Dev", "company": "Stripe"}'
        result = parse_telegram_message(text)
        self.assertEqual(result["mode"], "json")
        self.assertEqual(result["data"]["title"], "Backend Dev")
        self.assertEqual(result["data"]["source"], "telegram")  # default
        self.assertEqual(result["data"]["status"], "saved")  # default

    def test_parse_json_with_optional_fields(self):
        text = json.dumps(
            {
                "title": "SDE",
                "company": "Google",
                "url": "https://linkedin.com/jobs/123",
                "location": "Remote",
                "salary": "30-50L",
                "notes": "Referred by John",
                "priority": 4,
            }
        )
        result = parse_telegram_message(text)
        self.assertEqual(result["mode"], "json")
        self.assertEqual(result["data"]["source_url"], "https://linkedin.com/jobs/123")
        self.assertEqual(result["data"]["location"], "Remote")
        self.assertEqual(result["data"]["salary_range"], "30-50L")
        self.assertEqual(result["data"]["notes"], "Referred by John")
        self.assertEqual(result["data"]["priority"], 4)

    def test_parse_invalid_json(self):
        result = parse_telegram_message("{invalid json")
        self.assertEqual(result["mode"], "error")

    def test_parse_json_missing_required_fields(self):
        result = parse_telegram_message('{"title": "SDE"}')
        self.assertEqual(result["mode"], "error")
        self.assertIn("company", result["message"])

    # --- /add mode ---

    def test_parse_add_command(self):
        text = "/add\ntitle: Backend Engineer\ncompany: Stripe\nsource: linkedin\nstatus: applied"
        result = parse_telegram_message(text)
        self.assertEqual(result["mode"], "add")
        self.assertEqual(result["data"]["title"], "Backend Engineer")
        self.assertEqual(result["data"]["company"], "Stripe")

    def test_parse_add_command_minimal(self):
        text = "/add\ntitle: SDE\ncompany: Google"
        result = parse_telegram_message(text)
        self.assertEqual(result["mode"], "add")
        self.assertEqual(result["data"]["source"], "telegram")
        self.assertEqual(result["data"]["status"], "saved")

    def test_parse_add_command_empty(self):
        result = parse_telegram_message("/add")
        self.assertEqual(result["mode"], "error")

    # --- /email_txt mode ---

    def test_parse_email_txt(self):
        text = (
            "/email_txt\n"
            "From: no-reply@wellfound.com\n"
            "Subject: Your application to SDE at Google\n"
            "Body: You applied to SDE at Google on Wellfound."
        )
        result = parse_telegram_message(text)
        self.assertEqual(result["mode"], "email_txt")
        self.assertEqual(result["data"]["title"], "SDE")
        self.assertEqual(result["data"]["company"], "Google")
        self.assertEqual(result["data"]["source"], "wellfound")

    def test_parse_email_txt_empty(self):
        result = parse_telegram_message("/email_txt")
        self.assertEqual(result["mode"], "error")

    # --- /email_html mode ---

    def test_parse_email_html(self):
        text = (
            "/email_html\n"
            "<html><body>"
            "<p>From: no-reply@wellfound.com</p>"
            "<p>Subject: Your application to SDE at Razorpay</p>"
            "<p>You applied to SDE at Razorpay.</p>"
            "</body></html>"
        )
        result = parse_telegram_message(text)
        self.assertEqual(result["mode"], "email_html")
        # HTML is stripped and parsed as email text
        self.assertIn("title", result["data"])

    def test_parse_email_html_empty(self):
        result = parse_telegram_message("/email_html")
        self.assertEqual(result["mode"], "error")

    # --- /help and misc ---

    def test_parse_help(self):
        result = parse_telegram_message("/help")
        self.assertEqual(result["mode"], "help")
        self.assertIn("JobTracker", result["message"])

    def test_parse_start(self):
        result = parse_telegram_message("/start")
        self.assertEqual(result["mode"], "help")

    def test_parse_empty(self):
        result = parse_telegram_message("")
        self.assertEqual(result["mode"], "error")

    def test_parse_unknown_format(self):
        result = parse_telegram_message("random text that is not a command")
        # With AI enabled, unknown format routes to AI as "freeform"
        # Without AI, it returns error (graceful degradation)
        self.assertIn(result["mode"], ["freeform", "error"])


class TestTelegramWebhook(TestCase):
    """Tests for the webhook endpoint."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpass", email="test@example.com"
        )
        Source.objects.create(name="telegram")
        Source.objects.create(name="linkedin")
        self.factory = RequestFactory()

    def _make_request(self, body, secret="test-secret", chat_id="12345"):
        """Helper to create a webhook POST request."""
        message_body = json.dumps(
            {
                "update_id": 1,
                "message": {
                    "message_id": 1,
                    "chat": {"id": int(chat_id)},
                    "text": body,
                },
            }
        )
        request = self.factory.post(
            "/api/telegram/webhook/",
            data=message_body,
            content_type="application/json",
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=secret,
        )
        return request

    @patch("jobs.telegram_views._get_telegram_user")
    @patch("jobs.telegram_views._send_telegram_reply")
    def test_valid_json_creates_job(self, mock_reply, mock_get_user):
        mock_get_user.return_value = self.user
        with self.settings(
            TELEGRAM_BOT_TOKEN="test-token",
            TELEGRAM_CHAT_ID="12345",
            TELEGRAM_WEBHOOK_SECRET="test-secret",
        ):
            request = self._make_request(
                '{"title": "SDE", "company": "Google", "source": "linkedin"}'
            )
            response = telegram_webhook(request)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(Job.objects.count(), 1)
            job = Job.objects.first()
            self.assertEqual(job.title, "SDE")
            self.assertEqual(job.company, "Google")
            # Verify confirmation reply was sent
            mock_reply.assert_called_once()
            reply_text = mock_reply.call_args[0][1]
            self.assertIn("SDE", reply_text)

    def test_invalid_secret_returns_403(self):
        with self.settings(
            TELEGRAM_BOT_TOKEN="test-token",
            TELEGRAM_CHAT_ID="12345",
            TELEGRAM_WEBHOOK_SECRET="correct-secret",
        ):
            request = self._make_request(
                '{"title": "SDE", "company": "X"}', secret="wrong"
            )
            response = telegram_webhook(request)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(Job.objects.count(), 0)

    @patch("jobs.telegram_views._get_telegram_user")
    @patch("jobs.telegram_views._send_telegram_reply")
    def test_wrong_chat_id_ignored(self, mock_reply, mock_get_user):
        mock_get_user.return_value = self.user
        with self.settings(
            TELEGRAM_BOT_TOKEN="test-token",
            TELEGRAM_CHAT_ID="99999",
            TELEGRAM_WEBHOOK_SECRET="test-secret",
        ):
            request = self._make_request(
                '{"title": "SDE", "company": "X"}', chat_id="12345"
            )
            response = telegram_webhook(request)
            self.assertEqual(response.status_code, 200)  # 200 to prevent retries
            self.assertEqual(Job.objects.count(), 0)
            mock_reply.assert_not_called()

    @patch("jobs.telegram_views._send_telegram_reply")
    def test_help_command(self, mock_reply):
        with self.settings(
            TELEGRAM_BOT_TOKEN="test-token",
            TELEGRAM_CHAT_ID="12345",
            TELEGRAM_WEBHOOK_SECRET="test-secret",
        ):
            request = self._make_request("/help")
            response = telegram_webhook(request)
            self.assertEqual(response.status_code, 200)
            mock_reply.assert_called_once()
            reply_text = mock_reply.call_args[0][1]
            self.assertIn("JobTracker", reply_text)

    @patch("jobs.telegram_views._get_telegram_user")
    @patch("jobs.telegram_views._send_telegram_reply")
    def test_add_command_creates_job(self, mock_reply, mock_get_user):
        mock_get_user.return_value = self.user
        with self.settings(
            TELEGRAM_BOT_TOKEN="test-token",
            TELEGRAM_CHAT_ID="12345",
            TELEGRAM_WEBHOOK_SECRET="test-secret",
        ):
            request = self._make_request("/add\ntitle: Backend Dev\ncompany: Stripe")
            response = telegram_webhook(request)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(Job.objects.count(), 1)
            job = Job.objects.first()
            self.assertEqual(job.title, "Backend Dev")
            self.assertEqual(job.company, "Stripe")

    @patch("jobs.telegram_views._get_telegram_user")
    @patch("jobs.telegram_views._send_telegram_reply")
    def test_duplicate_job_not_created(self, mock_reply, mock_get_user):
        mock_get_user.return_value = self.user
        with self.settings(
            TELEGRAM_BOT_TOKEN="test-token",
            TELEGRAM_CHAT_ID="12345",
            TELEGRAM_WEBHOOK_SECRET="test-secret",
        ):
            # First request creates the job
            request1 = self._make_request('{"title": "SDE", "company": "Google"}')
            telegram_webhook(request1)
            self.assertEqual(Job.objects.count(), 1)

            # Second request should not create a duplicate
            request2 = self._make_request('{"title": "SDE", "company": "Google"}')
            telegram_webhook(request2)
            self.assertEqual(Job.objects.count(), 1)
