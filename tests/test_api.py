from django.test import TestCase
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from jobs.models import Job, Source, JobStatus


class TestJobAPI(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client = APIClient()
        self.client.login(username="ankit", password="testpass")
        self.source = Source.objects.create(name="manual")

    def test_list_jobs(self):
        Job.objects.create(title="SDE", company="Google", source=self.source, user=self.user)
        response = self.client.get("/api/jobs/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)

    def test_create_job(self):
        response = self.client.post("/api/jobs/", {
            "title": "Backend Engineer",
            "company": "Stripe",
            "source": str(self.source.id),
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Job.objects.count(), 1)

    def test_update_job_status(self):
        job = Job.objects.create(title="SDE", company="Google", source=self.source, user=self.user)
        response = self.client.patch(f"/api/jobs/{job.id}/", {"status": "applied"}, format="json")
        self.assertEqual(response.status_code, 200)
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.APPLIED)

    def test_unauthenticated_access_denied(self):
        self.client.logout()
        response = self.client.get("/api/jobs/")
        self.assertEqual(response.status_code, 403)
