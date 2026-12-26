import uuid
from django.conf import settings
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
    TELEGRAM = "telegram", "Telegram"
    REMINDER = "reminder", "Reminder"


class Source(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)

    def save(self, **kwargs):
        self.name = self.name.lower()
        super().save(**kwargs)

    def __str__(self):
        return self.name


class Tag(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Job(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="jobs",
    )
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
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contacts",
    )
    name = models.CharField(max_length=255)
    company = models.CharField(max_length=255, blank=True, default="")
    role = models.CharField(max_length=255, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    jobs = models.ManyToManyField(Job, blank=True, related_name="contacts")

    def __str__(self):
        return self.name


class ProcessedUpdate(models.Model):
    """Durable fallback for idempotency when Redis is unavailable.

    Each row records a Telegram update_id that was already processed.
    Auto-cleaned via the cleanup_processed_updates() management command.
    """

    update_id = models.CharField(max_length=64, unique=True, db_index=True)
    source = models.CharField(max_length=32, default="telegram")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"ProcessedUpdate({self.source}:{self.update_id})"
