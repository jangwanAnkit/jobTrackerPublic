from django.contrib.auth.models import User
from django.test import TestCase
from jobs.models import Job, Source, Activity
from jobs.email_parser import parse_job_email


class TestEmailParser(TestCase):
    def setUp(self):
        Source.objects.create(name="wellfound")
        Source.objects.create(name="linkedin")
        Source.objects.create(name="instahyre")
        Source.objects.create(name="email")

    def test_parse_wellfound_application_email(self):
        email_data = {
            "from": "no-reply@wellfound.com",
            "subject": "Your application to Backend Engineer at Stripe",
            "body": "You applied to Backend Engineer at Stripe on Wellfound.",
            "date": "2026-02-20T10:00:00Z",
        }
        result = parse_job_email(email_data)
        self.assertIsNotNone(result)
        self.assertEqual(result["title"], "Backend Engineer")
        self.assertEqual(result["company"], "Stripe")
        self.assertEqual(result["source"], "wellfound")
        self.assertEqual(result["status"], "applied")

    def test_parse_linkedin_application_email(self):
        email_data = {
            "from": "jobs-noreply@linkedin.com",
            "subject": "Your application was sent to Google",
            "body": "Your application for Software Engineer was sent to Google.",
            "date": "2026-02-20T10:00:00Z",
        }
        result = parse_job_email(email_data)
        self.assertIsNotNone(result)
        self.assertEqual(result["company"], "Google")
        self.assertEqual(result["source"], "linkedin")

    def test_creates_job_from_parsed_email(self):
        email_data = {
            "from": "no-reply@wellfound.com",
            "subject": "Your application to SDE at Razorpay",
            "body": "You applied to SDE at Razorpay.",
            "date": "2026-02-20T10:00:00Z",
        }
        result = parse_job_email(email_data)
        source = Source.objects.get(name=result["source"])
        user = User.objects.create_user(username="testuser", password="testpass")
        job = Job.objects.create(
            title=result["title"],
            company=result["company"],
            source=source,
            status=result["status"],
            user=user,
        )
        self.assertEqual(Job.objects.count(), 1)
        self.assertEqual(job.title, "SDE")

    def test_unknown_sender_uses_email_source(self):
        email_data = {
            "from": "hr@randomstartup.com",
            "subject": "Thanks for applying - Full Stack Developer",
            "body": "We received your application for Full Stack Developer.",
            "date": "2026-02-20T10:00:00Z",
        }
        result = parse_job_email(email_data)
        self.assertEqual(result["source"], "email")
