from django.test import TestCase
from django.contrib.auth.models import User
from jobs.models import Job, Source


class TestJobCreateView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        self.source = Source.objects.create(name="manual")

    def test_get_create_form(self):
        response = self.client.get("/add/")
        self.assertEqual(response.status_code, 200)

    def test_post_creates_job(self):
        response = self.client.post(
            "/add/",
            {
                "title": "Backend Engineer",
                "company": "Stripe",
                "source": str(self.source.id),
                "status": "saved",
                "priority": 3,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Job.objects.count(), 1)
        self.assertEqual(Job.objects.first().title, "Backend Engineer")


class TestJobDetailView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        source = Source.objects.create(name="manual")
        self.job = Job.objects.create(
            title="SDE", company="Google", source=source, user=self.user
        )

    def test_get_detail(self):
        response = self.client.get(f"/job/{self.job.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SDE")
        self.assertContains(response, "Google")

    def test_add_note(self):
        response = self.client.post(
            f"/job/{self.job.id}/note/", {"description": "Recruiter call scheduled"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.job.activities.count(), 1)


class TestKanbanView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        source = Source.objects.create(name="manual")
        Job.objects.create(
            title="SDE", company="Google", source=source, status="saved", user=self.user
        )
        Job.objects.create(
            title="Backend",
            company="Stripe",
            source=source,
            status="applied",
            user=self.user,
        )

    def test_kanban_page_loads(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SDE")
        self.assertContains(response, "Backend")

    def test_kanban_status_update(self):
        job = Job.objects.first()
        response = self.client.patch(
            f"/api/jobs/{job.id}/",
            {"status": "applied"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        job.refresh_from_db()
        self.assertEqual(job.status, "applied")


class TestJobListView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        source = Source.objects.create(name="manual")
        Job.objects.create(
            title="SDE", company="Google", source=source, status="saved", user=self.user
        )
        Job.objects.create(
            title="Backend",
            company="Stripe",
            source=source,
            status="applied",
            user=self.user,
        )

    def test_list_page_loads(self):
        response = self.client.get("/list/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SDE")

    def test_filter_by_status(self):
        response = self.client.get("/list/?status=applied")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Backend")
        self.assertNotContains(response, "SDE")


class TestJobEditView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        source = Source.objects.create(name="manual")
        self.job = Job.objects.create(
            title="SDE", company="Google", source=source, user=self.user
        )

    def test_get_edit_form(self):
        response = self.client.get(f"/job/{self.job.id}/edit/")
        self.assertEqual(response.status_code, 200)

    def test_post_updates_job(self):
        response = self.client.post(
            f"/job/{self.job.id}/edit/",
            {
                "title": "Senior SDE",
                "company": "Google",
                "source": str(self.job.source.id),
                "status": "applied",
                "priority": 4,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.job.refresh_from_db()
        self.assertEqual(self.job.title, "Senior SDE")


class TestAnalyticsView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="ankit", password="testpass"
        )
        self.client.login(username="ankit", password="testpass")
        self.source = Source.objects.create(name="manual")

    def test_analytics_page_loads(self):
        response = self.client.get("/analytics/")
        self.assertEqual(response.status_code, 200)

    def test_analytics_view_has_pipeline_breakdown(self):
        import json

        Job.objects.create(
            title="SDE",
            company="Google",
            source=self.source,
            status="applied",
            user=self.user,
        )
        Job.objects.create(
            title="Backend",
            company="Stripe",
            source=self.source,
            status="interview",
            user=self.user,
        )
        Job.objects.create(
            title="SRE",
            company="Amazon",
            source=self.source,
            status="applied",
            user=self.user,
        )
        response = self.client.get("/analytics/")
        assert response.status_code == 200
        context = response.context
        assert "pipeline_json" in context
        pipeline = json.loads(context["pipeline_json"])
        assert isinstance(pipeline, list)
        if pipeline:
            assert "status" in pipeline[0]
            assert "count" in pipeline[0]

    def test_analytics_view_has_timeframe_counts(self):
        from django.utils import timezone
        from datetime import timedelta

        now = timezone.now()
        Job.objects.create(
            title="Recent",
            company="Google",
            source=self.source,
            user=self.user,
            applied_at=now,
        )
        Job.objects.create(
            title="Old",
            company="Stripe",
            source=self.source,
            user=self.user,
            applied_at=now - timedelta(days=30),
        )
        response = self.client.get("/analytics/")
        assert response.status_code == 200
        context = response.context
        assert "today_count" in context
        assert "week_count" in context
        assert "month_count" in context
        assert isinstance(context["today_count"], int)

    def test_analytics_view_has_response_times(self):
        """Test that analytics view returns response time stats."""
        import json

        Job.objects.create(
            title="SDE",
            company="Google",
            source=self.source,
            status="applied",
            user=self.user,
        )
        response = self.client.get("/analytics/")
        assert response.status_code == 200
        context = response.context
        assert "response_times_json" in context
        times = json.loads(context["response_times_json"])
        assert "applied_to_response_avg" in times
        assert "applied_to_interview_avg" in times
        assert "interview_to_offer_avg" in times

    def test_analytics_view_has_monthly_timeline(self):
        """Test that analytics view returns monthly timeline data."""
        import json

        client = self.client
        user_with_jobs = {
            "user": self.user,
        }
        client.force_login(user_with_jobs["user"])
        response = client.get("/analytics/")
        assert response.status_code == 200
        context = response.context
        assert "timeline_json" in context
        timeline = json.loads(context["timeline_json"])
        assert isinstance(timeline, list)
        if timeline:
            assert "date" in timeline[0]
            assert "count" in timeline[0]

    def test_analytics_view_has_velocity_trend(self):
        """Test that analytics view returns velocity trend data."""
        import json

        client = self.client
        user_with_jobs = {
            "user": self.user,
        }
        client.force_login(user_with_jobs["user"])
        response = client.get("/analytics/")
        assert response.status_code == 200
        context = response.context
        assert "velocity_json" in context
        velocity = json.loads(context["velocity_json"])
        assert isinstance(velocity, list)
        if velocity:
            assert "date" in velocity[0]
            assert "rolling_7d" in velocity[0]

    def test_analytics_view_has_activity_heatmap(self):
        """Test that analytics view returns activity heatmap data."""
        import json

        client = self.client
        user_with_jobs = {
            "user": self.user,
        }
        client.force_login(user_with_jobs["user"])
        response = client.get("/analytics/")
        assert response.status_code == 200
        context = response.context
        assert "heatmap_json" in context
        heatmap = json.loads(context["heatmap_json"])
        assert isinstance(heatmap, dict)
        # Should have 7 day keys
        assert len(heatmap) == 7
        assert "Mon" in heatmap
        assert "Sun" in heatmap
        # Each day should have 24 hour entries
        for day_name, hours in heatmap.items():
            assert len(hours) == 24
