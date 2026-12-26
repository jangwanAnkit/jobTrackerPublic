import pytest
from django.contrib.auth.models import User
from django.test import TestCase
from jobs.models import Job, Activity, Contact, Tag, Source, JobStatus, ActivityType


class TestJobModel(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        self.source = Source.objects.create(name="wellfound")

    def test_create_job_with_required_fields(self):
        job = Job.objects.create(
            title="Backend Engineer",
            company="Stripe",
            source=self.source,
            user=self.user,
        )
        self.assertEqual(job.title, "Backend Engineer")
        self.assertEqual(job.status, JobStatus.SAVED)
        self.assertEqual(job.priority, 3)
        self.assertIsNotNone(job.id)

    def test_job_str(self):
        job = Job.objects.create(
            title="Backend Engineer",
            company="Stripe",
            source=self.source,
            user=self.user,
        )
        self.assertEqual(str(job), "Backend Engineer @ Stripe")

    def test_job_status_choices(self):
        job = Job.objects.create(
            title="SDE",
            company="Google",
            source=self.source,
            status=JobStatus.APPLIED,
            user=self.user,
        )
        self.assertEqual(job.status, "applied")

    def test_job_extra_jsonfield(self):
        job = Job.objects.create(
            title="SDE",
            company="Google",
            source=self.source,
            extra={"jd_url": "https://example.com/jd"},
            user=self.user,
        )
        self.assertEqual(job.extra["jd_url"], "https://example.com/jd")


class TestActivityModel(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        source = Source.objects.create(name="manual")
        self.job = Job.objects.create(title="SDE", company="Test", source=source, user=self.user)

    def test_create_activity(self):
        activity = Activity.objects.create(
            job=self.job,
            type=ActivityType.STATUS_CHANGE,
            description="Status changed to applied",
        )
        self.assertEqual(activity.job, self.job)
        self.assertIsNotNone(activity.created_at)

    def test_activity_ordering(self):
        a1 = Activity.objects.create(job=self.job, type=ActivityType.NOTE, description="First")
        a2 = Activity.objects.create(job=self.job, type=ActivityType.NOTE, description="Second")
        activities = list(Activity.objects.filter(job=self.job))
        self.assertEqual(activities[0], a2)  # newest first


class TestTagModel(TestCase):
    def test_tag_unique_name(self):
        Tag.objects.create(name="python")
        with self.assertRaises(Exception):
            Tag.objects.create(name="python")


class TestSourceModel(TestCase):
    def test_source_str(self):
        source = Source.objects.create(name="linkedin")
        self.assertEqual(str(source), "linkedin")

