# JobTracker Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a personal Job Search CRM with email-based ingestion, Kanban dashboard, and analytics.

**Architecture:** Django + DRF backend serving Django templates with HTMX for interactivity and Chart.js for analytics. PostgreSQL database with a "secretly generic" data model (JSONField, polymorphic activity log). Email ingestion via forwarded emails to a Django management command that polls a mailbox.

**Tech Stack:** Django 5.x, Django REST Framework, HTMX, Chart.js, PostgreSQL, Python 3.12+

---

## Task 1: Project Scaffolding

**Files:**
- Create: `pyproject.toml` (managed by uv)
- Create: `manage.py`
- Create: `config/settings.py`
- Create: `config/urls.py`
- Create: `config/wsgi.py`
- Create: `config/__init__.py`
- Create: `.gitignore`
- Create: `.env.example`
- Create: `jobs/__init__.py`
- Create: `jobs/apps.py`

**Step 1: Create `.gitignore`**

```
__pycache__/
*.py[cod]
*.env
db.sqlite3
.venv/
*.egg-info/
dist/
build/
staticfiles/
media/
```

**Step 2: Create virtual environment and install dependencies**

```bash
uv venv
source .venv/bin/activate
uv add django djangorestframework psycopg2-binary python-dotenv django-htmx
```

**Step 3: Scaffold Django project**

```bash
uv run django-admin startproject config .
uv run python manage.py startapp jobs
```

**Step 4: Create `.env.example`**

```
DEBUG=True
SECRET_KEY=change-me
DATABASE_URL=postgres://jobtracker:password@localhost:5432/jobtracker
ALLOWED_HOSTS=localhost,127.0.0.1
EMAIL_HOST=
EMAIL_PORT=
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
```

**Step 5: Update `config/settings.py`**

Add to INSTALLED_APPS:
```python
"rest_framework",
"django_htmx",
"jobs",
```

Add to MIDDLEWARE:
```python
"django_htmx.middleware.HtmxMiddleware",
```

Configure database for PostgreSQL using env vars.
Configure static files, templates dir, login redirect.

**Step 6: Create PostgreSQL database**

```bash
sudo -u postgres createuser jobtracker
sudo -u postgres createdb jobtracker -O jobtracker
sudo -u postgres psql -c "ALTER USER jobtracker PASSWORD 'password';"
```

**Step 7: Verify setup**

```bash
uv run python manage.py check
```
Expected: System check identified no issues.

**Step 8: Commit**

```bash
git add .gitignore pyproject.toml uv.lock manage.py config/ jobs/__init__.py jobs/apps.py .env.example
git commit -m "feat: scaffold Django project with dependencies"
```

---

## Task 2: Data Models

**Files:**
- Create: `jobs/models.py`
- Create: `jobs/admin.py`
- Create: `tests/__init__.py`
- Create: `tests/test_models.py`

**Step 1: Write the failing test**

```python
# tests/test_models.py
import pytest
from django.test import TestCase
from jobs.models import Job, Activity, Contact, Tag, Source, JobStatus, ActivityType


class TestJobModel(TestCase):
    def setUp(self):
        self.source = Source.objects.create(name="wellfound")

    def test_create_job_with_required_fields(self):
        job = Job.objects.create(
            title="Backend Engineer",
            company="Stripe",
            source=self.source,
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
        )
        self.assertEqual(str(job), "Backend Engineer @ Stripe")

    def test_job_status_choices(self):
        job = Job.objects.create(
            title="SDE",
            company="Google",
            source=self.source,
            status=JobStatus.APPLIED,
        )
        self.assertEqual(job.status, "applied")

    def test_job_extra_jsonfield(self):
        job = Job.objects.create(
            title="SDE",
            company="Google",
            source=self.source,
            extra={"jd_url": "https://example.com/jd"},
        )
        self.assertEqual(job.extra["jd_url"], "https://example.com/jd")


class TestActivityModel(TestCase):
    def setUp(self):
        source = Source.objects.create(name="manual")
        self.job = Job.objects.create(title="SDE", company="Test", source=source)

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
```

**Step 2: Run test to verify it fails**

```bash
uv run python manage.py test tests.test_models -v 2
```
Expected: FAIL — models don't exist yet.

**Step 3: Write the models**

```python
# jobs/models.py
import uuid
from django.db import models


class JobStatus(models.TextChoices):
    SAVED = "saved", "Saved"
    APPLIED = "applied", "Applied"
    ASSESSMENT = "assessment", "Assessment"
    INTERVIEW = "interview", "Interview"
    OFFER = "offer", "Offer"
    REJECTED = "rejected", "Rejected"
    GHOSTED = "ghosted", "Ghosted"
    ARCHIVED = "archived", "Archived"


class ActivityType(models.TextChoices):
    STATUS_CHANGE = "status_change", "Status Change"
    NOTE = "note", "Note"
    EMAIL = "email", "Email"
    REMINDER = "reminder", "Reminder"


class Source(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Tag(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Job(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    company = models.CharField(max_length=255)
    location = models.CharField(max_length=255, blank=True, default="")
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="jobs")
    source_url = models.URLField(blank=True, default="", db_index=True)
    status = models.CharField(
        max_length=20,
        choices=JobStatus.choices,
        default=JobStatus.SAVED,
    )
    salary_range = models.CharField(max_length=100, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    priority = models.IntegerField(default=3)
    applied_at = models.DateTimeField(null=True, blank=True)
    last_activity_at = models.DateTimeField(auto_now=True)
    tags = models.ManyToManyField(Tag, blank=True, related_name="jobs")
    extra = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.title} @ {self.company}"


class Activity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="activities")
    type = models.CharField(max_length=20, choices=ActivityType.choices)
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.type}: {self.description[:50]}"


class Contact(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    company = models.CharField(max_length=255, blank=True, default="")
    role = models.CharField(max_length=255, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    jobs = models.ManyToManyField(Job, blank=True, related_name="contacts")

    def __str__(self):
        return self.name
```

**Step 4: Register models in admin**

```python
# jobs/admin.py
from django.contrib import admin
from .models import Job, Activity, Contact, Tag, Source


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ["title", "company", "status", "source", "priority", "applied_at", "updated_at"]
    list_filter = ["status", "source", "priority"]
    search_fields = ["title", "company"]
    filter_horizontal = ["tags"]


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ["job", "type", "description", "created_at"]
    list_filter = ["type"]


@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ["name", "company", "role", "email"]
    search_fields = ["name", "company"]


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ["name"]


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ["name"]
```

**Step 5: Create and run migrations**

```bash
uv run python manage.py makemigrations jobs
uv run python manage.py migrate
```

**Step 6: Run tests to verify they pass**

```bash
uv run python manage.py test tests.test_models -v 2
```
Expected: All PASS.

**Step 7: Create superuser and seed sources**

```bash
uv run python manage.py createsuperuser
```

Create a management command to seed default sources:

```python
# jobs/management/commands/seed_sources.py
from django.core.management.base import BaseCommand
from jobs.models import Source


class Command(BaseCommand):
    help = "Seed default job sources"

    def handle(self, *args, **options):
        sources = ["wellfound", "linkedin", "instahyre", "naukri", "email", "manual", "referral", "other"]
        for name in sources:
            Source.objects.get_or_create(name=name)
            self.stdout.write(f"  ✓ {name}")
        self.stdout.write(self.style.SUCCESS("Sources seeded."))
```

```bash
uv run python manage.py seed_sources
```

**Step 8: Commit**

```bash
git add jobs/ tests/
git commit -m "feat: add core data models (Job, Activity, Contact, Tag, Source)"
```

---

## Task 3: DRF Serializers & API Endpoints

**Files:**
- Create: `jobs/serializers.py`
- Create: `jobs/api_views.py`
- Create: `jobs/api_urls.py`
- Modify: `config/urls.py`
- Create: `tests/test_api.py`

**Step 1: Write failing API tests**

```python
# tests/test_api.py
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
        Job.objects.create(title="SDE", company="Google", source=self.source)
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
        job = Job.objects.create(title="SDE", company="Google", source=self.source)
        response = self.client.patch(f"/api/jobs/{job.id}/", {"status": "applied"}, format="json")
        self.assertEqual(response.status_code, 200)
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.APPLIED)

    def test_unauthenticated_access_denied(self):
        self.client.logout()
        response = self.client.get("/api/jobs/")
        self.assertEqual(response.status_code, 403)
```

**Step 2: Run tests — expect FAIL**

```bash
uv run python manage.py test tests.test_api -v 2
```

**Step 3: Write serializers**

```python
# jobs/serializers.py
from rest_framework import serializers
from .models import Job, Activity, Contact, Tag, Source


class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ["id", "name"]


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "name"]


class ActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Activity
        fields = ["id", "job", "type", "description", "created_at"]
        read_only_fields = ["id", "created_at"]


class JobSerializer(serializers.ModelSerializer):
    tags = TagSerializer(many=True, read_only=True)
    source_name = serializers.CharField(source="source.name", read_only=True)

    class Meta:
        model = Job
        fields = [
            "id", "title", "company", "location", "source", "source_name",
            "source_url", "status", "salary_range", "notes", "priority",
            "applied_at", "last_activity_at", "tags", "extra",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "last_activity_at"]


class JobCreateSerializer(serializers.ModelSerializer):
    tags = serializers.SlugRelatedField(
        many=True, slug_field="name", queryset=Tag.objects.all(), required=False
    )

    class Meta:
        model = Job
        fields = [
            "title", "company", "location", "source", "source_url",
            "status", "salary_range", "notes", "priority", "applied_at",
            "tags", "extra",
        ]


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = ["id", "name", "company", "role", "email", "jobs"]
```

**Step 4: Write API views**

```python
# jobs/api_views.py
from rest_framework import viewsets, permissions
from .models import Job, Activity, Contact, Tag, Source
from .serializers import (
    JobSerializer, JobCreateSerializer, ActivitySerializer,
    ContactSerializer, TagSerializer, SourceSerializer,
)


class JobViewSet(viewsets.ModelViewSet):
    queryset = Job.objects.select_related("source").prefetch_related("tags").all()
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return JobCreateSerializer
        return JobSerializer


class ActivityViewSet(viewsets.ModelViewSet):
    serializer_class = ActivitySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Activity.objects.filter(job_id=self.kwargs.get("job_pk"))


class TagViewSet(viewsets.ModelViewSet):
    queryset = Tag.objects.all()
    serializer_class = TagSerializer
    permission_classes = [permissions.IsAuthenticated]


class SourceViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Source.objects.all()
    serializer_class = SourceSerializer
    permission_classes = [permissions.IsAuthenticated]
```

**Step 5: Wire up URLs**

```python
# jobs/api_urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .api_views import JobViewSet, TagViewSet, SourceViewSet

router = DefaultRouter()
router.register(r"jobs", JobViewSet)
router.register(r"tags", TagViewSet)
router.register(r"sources", SourceViewSet)

urlpatterns = [
    path("", include(router.urls)),
]
```

```python
# config/urls.py — add:
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("jobs.api_urls")),
]
```

**Step 6: Run tests — expect PASS**

```bash
uv run python manage.py test tests.test_api -v 2
```

**Step 7: Commit**

```bash
git add jobs/serializers.py jobs/api_views.py jobs/api_urls.py config/urls.py tests/test_api.py
git commit -m "feat: add DRF API endpoints for jobs, tags, sources"
```

---

## Task 4: Django Templates Base + Auth Views

**Files:**
- Create: `templates/base.html`
- Create: `templates/registration/login.html`
- Create: `jobs/views.py`
- Create: `jobs/urls.py`
- Modify: `config/urls.py`
- Modify: `config/settings.py`
- Create: `static/css/style.css`

**Step 1: Create base template with HTMX + Chart.js CDN links**

```html
<!-- templates/base.html -->
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{% block title %}JobTracker{% endblock %}</title>
    {% load static %}
    <link rel="stylesheet" href="{% static 'css/style.css' %}">
    <script src="https://unpkg.com/htmx.org@2.0.4"></script>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
</head>
<body>
    <nav>
        <a href="{% url 'kanban' %}">Kanban</a>
        <a href="{% url 'job_list' %}">List</a>
        <a href="{% url 'analytics' %}">Analytics</a>
        <a href="{% url 'job_create' %}">+ Add Job</a>
        <a href="{% url 'logout' %}">Logout</a>
    </nav>
    <main>
        {% block content %}{% endblock %}
    </main>
</body>
</html>
```

**Step 2: Create login template**

```html
<!-- templates/registration/login.html -->
{% extends "base.html" %}
{% block title %}Login — JobTracker{% endblock %}
{% block content %}
<div class="login-form">
    <h1>JobTracker</h1>
    <form method="post">
        {% csrf_token %}
        {{ form.as_p }}
        <button type="submit">Login</button>
    </form>
</div>
{% endblock %}
```

**Step 3: Configure settings for templates and static files**

In `config/settings.py`:
```python
TEMPLATES[0]["DIRS"] = [BASE_DIR / "templates"]
STATICFILES_DIRS = [BASE_DIR / "static"]
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/accounts/login/"
```

**Step 4: Create basic view stubs + URL wiring**

```python
# jobs/views.py
from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def kanban(request):
    return render(request, "jobs/kanban.html")


@login_required
def job_list(request):
    return render(request, "jobs/job_list.html")


@login_required
def analytics(request):
    return render(request, "analytics/dashboard.html")
```

```python
# jobs/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path("", views.kanban, name="kanban"),
    path("list/", views.job_list, name="job_list"),
    path("analytics/", views.analytics, name="analytics"),
]
```

Update `config/urls.py`:
```python
urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("jobs.api_urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include("jobs.urls")),
]
```

**Step 5: Create minimal `static/css/style.css`**

Basic CSS for layout — nav bar, card styles, kanban columns. Keep minimal and functional.

**Step 6: Verify — run server, login works**

```bash
uv run python manage.py runserver
# Visit http://localhost:8000 → redirects to login
# Login → redirects to kanban (empty for now)
```

**Step 7: Commit**

```bash
git add templates/ static/ jobs/views.py jobs/urls.py config/
git commit -m "feat: add base templates, auth views, and URL routing"
```

---

## Task 5: Manual Job Add (Form View)

**Files:**
- Create: `jobs/forms.py`
- Modify: `jobs/views.py`
- Create: `templates/jobs/job_form.html`
- Modify: `jobs/urls.py`
- Create: `tests/test_views.py`

**Step 1: Write failing test**

```python
# tests/test_views.py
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
        response = self.client.post("/add/", {
            "title": "Backend Engineer",
            "company": "Stripe",
            "source": str(self.source.id),
            "status": "saved",
            "priority": 3,
        })
        self.assertEqual(response.status_code, 302)  # redirect after create
        self.assertEqual(Job.objects.count(), 1)
        self.assertEqual(Job.objects.first().title, "Backend Engineer")
```

**Step 2: Run test — expect FAIL**

```bash
uv run python manage.py test tests.test_views -v 2
```

**Step 3: Create form, view, and template**

```python
# jobs/forms.py
from django import forms
from .models import Job


class JobForm(forms.ModelForm):
    class Meta:
        model = Job
        fields = [
            "title", "company", "location", "source", "source_url",
            "status", "salary_range", "notes", "priority", "applied_at", "tags",
        ]
        widgets = {
            "applied_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }
```

Add to `jobs/views.py`:
```python
from django.shortcuts import redirect
from .forms import JobForm
from .models import Job, Activity, ActivityType


@login_required
def job_create(request):
    if request.method == "POST":
        form = JobForm(request.POST)
        if form.is_valid():
            job = form.save()
            Activity.objects.create(
                job=job,
                type=ActivityType.STATUS_CHANGE,
                description=f"Job created with status: {job.status}",
            )
            return redirect("job_detail", pk=job.pk)
    else:
        form = JobForm()
    return render(request, "jobs/job_form.html", {"form": form})
```

```html
<!-- templates/jobs/job_form.html -->
{% extends "base.html" %}
{% block title %}Add Job — JobTracker{% endblock %}
{% block content %}
<h1>Add Job</h1>
<form method="post">
    {% csrf_token %}
    {{ form.as_div }}
    <button type="submit">Save Job</button>
</form>
{% endblock %}
```

Add to `jobs/urls.py`:
```python
path("add/", views.job_create, name="job_create"),
```

**Step 4: Run tests — expect PASS**

```bash
uv run python manage.py test tests.test_views -v 2
```

**Step 5: Commit**

```bash
git add jobs/forms.py jobs/views.py jobs/urls.py templates/jobs/job_form.html tests/test_views.py
git commit -m "feat: add manual job creation form"
```

---

## Task 6: Job Detail View + Activity Timeline

**Files:**
- Modify: `jobs/views.py`
- Create: `templates/jobs/job_detail.html`
- Create: `templates/jobs/partials/activity_list.html`
- Modify: `jobs/urls.py`
- Modify: `tests/test_views.py`

**Step 1: Write failing test**

```python
# Add to tests/test_views.py
class TestJobDetailView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        source = Source.objects.create(name="manual")
        self.job = Job.objects.create(title="SDE", company="Google", source=source)

    def test_get_detail(self):
        response = self.client.get(f"/job/{self.job.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SDE")
        self.assertContains(response, "Google")

    def test_add_note(self):
        response = self.client.post(f"/job/{self.job.id}/note/", {"description": "Recruiter call scheduled"})
        self.assertEqual(response.status_code, 200)  # HTMX partial
        self.assertEqual(self.job.activities.count(), 1)
```

**Step 2: Run test — FAIL**

**Step 3: Implement detail view + add note**

```python
# Add to jobs/views.py
from django.shortcuts import get_object_or_404


@login_required
def job_detail(request, pk):
    job = get_object_or_404(Job.objects.prefetch_related("activities", "tags", "contacts"), pk=pk)
    return render(request, "jobs/job_detail.html", {"job": job})


@login_required
def job_add_note(request, pk):
    job = get_object_or_404(Job, pk=pk)
    if request.method == "POST":
        description = request.POST.get("description", "").strip()
        if description:
            Activity.objects.create(job=job, type=ActivityType.NOTE, description=description)
    activities = job.activities.all()
    return render(request, "jobs/partials/activity_list.html", {"activities": activities})
```

Job detail template shows all job fields, edit button, activity timeline, and "add note" form with HTMX post that swaps the activity list partial.

Add to `jobs/urls.py`:
```python
path("job/<uuid:pk>/", views.job_detail, name="job_detail"),
path("job/<uuid:pk>/note/", views.job_add_note, name="job_add_note"),
```

**Step 4: Run tests — PASS**

**Step 5: Commit**

```bash
git add jobs/views.py jobs/urls.py templates/jobs/ tests/test_views.py
git commit -m "feat: add job detail view with activity timeline and notes"
```

---

## Task 7: Kanban Board View

**Files:**
- Modify: `jobs/views.py`
- Create: `templates/jobs/kanban.html`
- Create: `templates/jobs/partials/kanban_card.html`
- Modify: `tests/test_views.py`

**Step 1: Write failing test**

```python
# Add to tests/test_views.py
class TestKanbanView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        source = Source.objects.create(name="manual")
        Job.objects.create(title="SDE", company="Google", source=source, status="saved")
        Job.objects.create(title="Backend", company="Stripe", source=source, status="applied")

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
```

**Step 2: Run tests — FAIL**

**Step 3: Implement kanban view**

```python
# Update jobs/views.py kanban function
@login_required
def kanban(request):
    jobs = Job.objects.select_related("source").exclude(status__in=["archived"])
    columns = {}
    for status, label in JobStatus.choices:
        if status != "archived":
            columns[status] = {"label": label, "jobs": jobs.filter(status=status)}
    return render(request, "jobs/kanban.html", {"columns": columns})
```

Kanban template renders columns, each containing job cards. Uses HTMX + Sortable.js (CDN) for drag-drop. On drop, HTMX sends PATCH to `/api/jobs/{id}/` with new status. Also creates an Activity record for status changes via a signal or API override.

**Step 4: Run tests — PASS**

**Step 5: Commit**

```bash
git add jobs/views.py templates/jobs/kanban.html templates/jobs/partials/ tests/test_views.py
git commit -m "feat: add kanban board with drag-drop status updates"
```

---

## Task 8: List View with Filters

**Files:**
- Modify: `jobs/views.py`
- Create: `templates/jobs/job_list.html`
- Create: `templates/jobs/partials/job_table.html`
- Modify: `tests/test_views.py`

**Step 1: Write failing test**

```python
# Add to tests/test_views.py
class TestJobListView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        source = Source.objects.create(name="manual")
        Job.objects.create(title="SDE", company="Google", source=source, status="saved")
        Job.objects.create(title="Backend", company="Stripe", source=source, status="applied")

    def test_list_page_loads(self):
        response = self.client.get("/list/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SDE")

    def test_filter_by_status(self):
        response = self.client.get("/list/?status=applied")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Backend")
        self.assertNotContains(response, "SDE")
```

**Step 2: Run tests — FAIL**

**Step 3: Implement list view**

```python
# Update jobs/views.py
@login_required
def job_list(request):
    jobs = Job.objects.select_related("source").all()
    status = request.GET.get("status")
    source = request.GET.get("source")
    q = request.GET.get("q")
    if status:
        jobs = jobs.filter(status=status)
    if source:
        jobs = jobs.filter(source__name=source)
    if q:
        jobs = jobs.filter(title__icontains=q) | jobs.filter(company__icontains=q)
    sources = Source.objects.all()
    context = {
        "jobs": jobs,
        "statuses": JobStatus.choices,
        "sources": sources,
        "current_status": status,
        "current_source": source,
        "current_q": q or "",
    }
    if request.htmx:
        return render(request, "jobs/partials/job_table.html", context)
    return render(request, "jobs/job_list.html", context)
```

List template with filter bar (dropdowns for status/source, search input). HTMX swaps table on filter change. Table shows title, company, status, source, priority, applied date, with links to detail.

**Step 4: Run tests — PASS**

**Step 5: Commit**

```bash
git add jobs/views.py templates/jobs/job_list.html templates/jobs/partials/job_table.html tests/test_views.py
git commit -m "feat: add filterable job list view"
```

---

## Task 9: Analytics Dashboard

**Files:**
- Modify: `jobs/views.py`
- Create: `templates/analytics/dashboard.html`
- Modify: `tests/test_views.py`

**Step 1: Write failing test**

```python
# Add to tests/test_views.py
class TestAnalyticsView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")

    def test_analytics_page_loads(self):
        response = self.client.get("/analytics/")
        self.assertEqual(response.status_code, 200)
```

**Step 2: Run test — FAIL**

**Step 3: Implement analytics view**

```python
# Add to jobs/views.py
from django.db.models import Count, Q
from django.utils import timezone
from datetime import timedelta


@login_required
def analytics(request):
    now = timezone.now()
    total = Job.objects.count()
    applied = Job.objects.exclude(status="saved").count()
    responded = Job.objects.filter(
        status__in=["assessment", "interview", "offer", "rejected"]
    ).count()
    interviews = Job.objects.filter(status__in=["interview", "offer"]).count()
    ghosted = Job.objects.filter(status="ghosted").count()

    response_rate = (responded / applied * 100) if applied else 0
    interview_rate = (interviews / responded * 100) if responded else 0
    ghost_rate = (ghosted / applied * 100) if applied else 0

    # Applications per week (last 8 weeks)
    weeks = []
    for i in range(7, -1, -1):
        week_start = now - timedelta(weeks=i + 1)
        week_end = now - timedelta(weeks=i)
        count = Job.objects.filter(applied_at__gte=week_start, applied_at__lt=week_end).count()
        weeks.append({"label": week_start.strftime("%b %d"), "count": count})

    # Jobs by source
    by_source = list(
        Job.objects.values("source__name")
        .annotate(count=Count("id"))
        .order_by("-count")
    )

    context = {
        "total": total,
        "applied": applied,
        "response_rate": round(response_rate, 1),
        "interview_rate": round(interview_rate, 1),
        "ghost_rate": round(ghost_rate, 1),
        "weeks_json": weeks,
        "by_source": by_source,
    }
    return render(request, "analytics/dashboard.html", context)
```

Analytics template shows stat cards at top (total, applied, response rate, interview rate, ghost rate) and two Chart.js charts: applications/week bar chart and jobs by source doughnut chart. Chart data passed via `{{ weeks_json|safe }}` in `<script>` tag.

**Step 4: Run tests — PASS**

**Step 5: Commit**

```bash
git add jobs/views.py templates/analytics/ tests/test_views.py
git commit -m "feat: add analytics dashboard with charts"
```

---

## Task 10: Email Ingestion

**Files:**
- Create: `jobs/email_parser.py`
- Create: `jobs/management/commands/process_emails.py`
- Create: `tests/test_email_parser.py`

**Step 1: Write failing tests**

```python
# tests/test_email_parser.py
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
        # Simulate what management command does
        source = Source.objects.get(name=result["source"])
        job = Job.objects.create(
            title=result["title"],
            company=result["company"],
            source=source,
            status=result["status"],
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
```

**Step 2: Run tests — FAIL**

```bash
uv run python manage.py test tests.test_email_parser -v 2
```

**Step 3: Implement email parser**

```python
# jobs/email_parser.py
import re

# Map sender domains to source names
SOURCE_MAP = {
    "wellfound.com": "wellfound",
    "angel.co": "wellfound",
    "linkedin.com": "linkedin",
    "instahyre.com": "instahyre",
    "naukri.com": "naukri",
}

# Patterns to extract job title and company from subject lines
SUBJECT_PATTERNS = [
    # "Your application to {title} at {company}"
    r"application to (.+?) at (.+)",
    # "Your application was sent to {company}"
    r"application.*sent to (.+)",
    # "Thanks for applying - {title}"
    r"thanks for applying.*?[-–:]\s*(.+)",
    # "Application received: {title} at {company}"
    r"application received.*?:\s*(.+?) at (.+)",
    # "You applied for {title} at {company}"
    r"applied for (.+?) at (.+)",
]

STATUS_KEYWORDS = {
    "interview": ["interview scheduled", "interview invitation", "schedule your interview"],
    "rejected": ["we regret", "not moving forward", "unfortunately", "we will not be"],
    "assessment": ["assessment", "coding challenge", "take-home", "online test"],
    "offer": ["offer letter", "we are pleased to offer"],
    "applied": ["application received", "application was sent", "you applied", "thanks for applying"],
}


def detect_source(from_address):
    """Detect job board source from sender email domain."""
    from_lower = from_address.lower()
    for domain, source in SOURCE_MAP.items():
        if domain in from_lower:
            return source
    return "email"


def detect_status(subject, body):
    """Detect job status from email content."""
    text = f"{subject} {body}".lower()
    for status, keywords in STATUS_KEYWORDS.items():
        for keyword in keywords:
            if keyword in text:
                return status
    return "applied"


def extract_title_company(subject):
    """Extract job title and company from email subject."""
    for pattern in SUBJECT_PATTERNS:
        match = re.search(pattern, subject, re.IGNORECASE)
        if match:
            groups = match.groups()
            if len(groups) == 2:
                return groups[0].strip(), groups[1].strip()
            elif len(groups) == 1:
                return groups[0].strip(), ""
    return subject.strip(), ""


def parse_job_email(email_data):
    """Parse a forwarded job email into structured job data."""
    from_addr = email_data.get("from", "")
    subject = email_data.get("subject", "")
    body = email_data.get("body", "")
    date = email_data.get("date", "")

    source = detect_source(from_addr)
    status = detect_status(subject, body)
    title, company = extract_title_company(subject)

    return {
        "title": title,
        "company": company,
        "source": source,
        "status": status,
        "raw_subject": subject,
        "raw_from": from_addr,
        "date": date,
    }
```

**Step 4: Implement management command to fetch and process emails**

```python
# jobs/management/commands/process_emails.py
import imaplib
import email
from email.header import decode_header
from django.core.management.base import BaseCommand
from django.conf import settings
from jobs.models import Job, Source, Activity, ActivityType
from jobs.email_parser import parse_job_email


class Command(BaseCommand):
    help = "Fetch and process forwarded job emails from mailbox"

    def handle(self, *args, **options):
        host = settings.EMAIL_HOST
        user = settings.EMAIL_HOST_USER
        password = settings.EMAIL_HOST_PASSWORD

        mail = imaplib.IMAP4_SSL(host)
        mail.login(user, password)
        mail.select("INBOX")

        # Search for unread emails
        status, messages = mail.search(None, "UNSEEN")
        if status != "OK":
            self.stdout.write("No messages found.")
            return

        for num in messages[0].split():
            status, data = mail.fetch(num, "(RFC822)")
            if status != "OK":
                continue

            msg = email.message_from_bytes(data[0][1])
            subject = self._decode_header(msg["Subject"])
            from_addr = self._decode_header(msg["From"])
            date = msg["Date"]

            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        body = part.get_payload(decode=True).decode(errors="replace")
                        break
            else:
                body = msg.get_payload(decode=True).decode(errors="replace")

            email_data = {
                "from": from_addr,
                "subject": subject,
                "body": body,
                "date": date,
            }

            parsed = parse_job_email(email_data)
            self._upsert_job(parsed, email_data)
            self.stdout.write(f"  ✓ {parsed['title']} @ {parsed['company']} [{parsed['status']}]")

        mail.logout()
        self.stdout.write(self.style.SUCCESS("Email processing complete."))

    def _decode_header(self, value):
        if value is None:
            return ""
        decoded, encoding = decode_header(value)[0]
        if isinstance(decoded, bytes):
            return decoded.decode(encoding or "utf-8", errors="replace")
        return decoded

    def _upsert_job(self, parsed, raw_email):
        source, _ = Source.objects.get_or_create(name=parsed["source"])

        # Try to find existing job by title + company
        existing = Job.objects.filter(
            title__iexact=parsed["title"],
            company__iexact=parsed["company"],
        ).first()

        if existing:
            old_status = existing.status
            if old_status != parsed["status"]:
                existing.status = parsed["status"]
                existing.save()
                Activity.objects.create(
                    job=existing,
                    type=ActivityType.EMAIL,
                    description=f"Email: {parsed['raw_subject']} → status changed from {old_status} to {parsed['status']}",
                )
        else:
            job = Job.objects.create(
                title=parsed["title"],
                company=parsed["company"],
                source=source,
                status=parsed["status"],
                extra={"raw_email_subject": parsed["raw_subject"]},
            )
            Activity.objects.create(
                job=job,
                type=ActivityType.EMAIL,
                description=f"Created from email: {parsed['raw_subject']}",
            )
```

**Step 5: Run tests — PASS**

```bash
uv run python manage.py test tests.test_email_parser -v 2
```

**Step 6: Commit**

```bash
git add jobs/email_parser.py jobs/management/commands/process_emails.py tests/test_email_parser.py
git commit -m "feat: add email parser and process_emails management command"
```

---

## Task 11: Job Edit View

**Files:**
- Modify: `jobs/views.py`
- Create: `templates/jobs/job_edit.html`
- Modify: `jobs/urls.py`
- Modify: `tests/test_views.py`

**Step 1: Write failing test**

```python
# Add to tests/test_views.py
class TestJobEditView(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ankit", password="testpass")
        self.client.login(username="ankit", password="testpass")
        source = Source.objects.create(name="manual")
        self.job = Job.objects.create(title="SDE", company="Google", source=source)

    def test_get_edit_form(self):
        response = self.client.get(f"/job/{self.job.id}/edit/")
        self.assertEqual(response.status_code, 200)

    def test_post_updates_job(self):
        response = self.client.post(f"/job/{self.job.id}/edit/", {
            "title": "Senior SDE",
            "company": "Google",
            "source": str(self.job.source.id),
            "status": "applied",
            "priority": 4,
        })
        self.assertEqual(response.status_code, 302)
        self.job.refresh_from_db()
        self.assertEqual(self.job.title, "Senior SDE")
```

**Step 2: Run test — FAIL**

**Step 3: Implement edit view**

```python
# Add to jobs/views.py
@login_required
def job_edit(request, pk):
    job = get_object_or_404(Job, pk=pk)
    old_status = job.status
    if request.method == "POST":
        form = JobForm(request.POST, instance=job)
        if form.is_valid():
            job = form.save()
            if old_status != job.status:
                Activity.objects.create(
                    job=job,
                    type=ActivityType.STATUS_CHANGE,
                    description=f"Status changed from {old_status} to {job.status}",
                )
            return redirect("job_detail", pk=job.pk)
    else:
        form = JobForm(instance=job)
    return render(request, "jobs/job_edit.html", {"form": form, "job": job})
```

Add to `jobs/urls.py`:
```python
path("job/<uuid:pk>/edit/", views.job_edit, name="job_edit"),
```

**Step 4: Run tests — PASS**

**Step 5: Commit**

```bash
git add jobs/views.py jobs/urls.py templates/jobs/job_edit.html tests/test_views.py
git commit -m "feat: add job edit view with status change tracking"
```

---

## Task 12: Styling & Polish

> **UI Spec:** Follow `docs/plans/2026-02-20-ui-design-spec.md` exactly.

**Files:**
- Modify: `static/css/style.css`
- Modify: `templates/base.html` (add JetBrains Mono, SortableJS CDN)
- Modify: all templates as needed

**Step 1: Update `templates/base.html`**

Add JetBrains Mono font, SortableJS CDN link. Configure Chart.js monochrome defaults in a `<script>` block:

```js
Chart.defaults.color = '#888';
Chart.defaults.borderColor = '#333';
Chart.defaults.font.family = "'JetBrains Mono', monospace";
Chart.defaults.font.size = 11;
```

**Step 2: Write `static/css/style.css`**

Single file, under 200 lines. Follow the UI spec:
- Black bg (#000), white text (#fff), JetBrains Mono 13px
- No rounded corners, no shadows, no gradients, no animations
- Status badges: border-only, uppercase, 11px, colored by status (green=offer, red=rejected, white=default, gray=ghosted/archived)
- Nav: single line, uppercase, active=underlined, border-bottom separator
- Kanban: CSS Grid columns, cards with 1px border, no background
- Table: border-collapse, row borders, uppercase muted headers, priority as █ blocks
- Forms: transparent bg inputs, 1px border, inverted submit button
- Analytics: large stat numbers, Chart.js with white bars on black
- Login: centered, minimal

**Step 3: Update all templates to use proper CSS classes**

Ensure all templates use the class names defined in the CSS. No inline styles.

**Step 4: Verify all views look correct**

```bash
uv run python manage.py runserver
```

Walk through every view: login → kanban → list → detail → add → edit → analytics.

**Step 5: Commit**

```bash
git add static/ templates/
git commit -m "style: add monochrome terminal UI (JetBrains Mono, black/white)"
```

---

## Task 13: Cron Setup for Email Processing

**Files:**
- Create: `scripts/crontab.txt`

**Step 1: Create cron configuration**

```
# Process job emails every 15 minutes
*/15 * * * * cd /path/to/jobTracker && uv run python manage.py process_emails >> /var/log/jobtracker/email.log 2>&1
```

**Step 2: Document deployment setup in README**

**Step 3: Commit**

```bash
git add scripts/ README.md
git commit -m "docs: add cron setup and deployment instructions"
```

---

## Task 14: Deployment Configuration

**Files:**
- Create: `Dockerfile` (optional, if using Docker)
- Create: `README.md`
- Modify: `config/settings.py` (production settings)

**Step 1: Create README with setup instructions**

Cover:
- Local development setup
- PostgreSQL setup
- Environment variables
- Email forwarding setup (Gmail filter → `jobs@domain`)
- Mailbox configuration for IMAP
- Cron setup
- VPS deployment steps (gunicorn + nginx)

**Step 2: Add production settings**

Separate DEBUG/production config via env vars. Configure STATIC_ROOT, ALLOWED_HOSTS from env.

**Step 3: Commit**

```bash
git add README.md Dockerfile config/settings.py
git commit -m "docs: add README and deployment configuration"
```

---

## Summary

| Task | Description | Dependencies |
|------|-------------|-------------|
| 1 | Project scaffolding | None |
| 2 | Data models | Task 1 |
| 3 | DRF API endpoints | Task 2 |
| 4 | Base templates + auth | Task 1 |
| 5 | Manual job add form | Tasks 2, 4 |
| 6 | Job detail + activity timeline | Tasks 2, 4 |
| 7 | Kanban board | Tasks 2, 3, 4 |
| 8 | List view with filters | Tasks 2, 4 |
| 9 | Analytics dashboard | Tasks 2, 4 |
| 10 | Email ingestion | Task 2 |
| 11 | Job edit view | Tasks 2, 4, 5 |
| 12 | Styling & polish | Tasks 4-9 |
| 13 | Cron setup | Task 10 |
| 14 | Deployment config | All |
