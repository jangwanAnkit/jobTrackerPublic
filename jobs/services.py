import logging
from typing import Optional

from django.utils import timezone
from rapidfuzz import fuzz, process

from jobs.models import Job, Source, Activity, ActivityType

logger = logging.getLogger(__name__)

ACTIVITY_TYPE_MAP = {
    "applied": ActivityType.STATUS_CHANGE,
    "assessment": ActivityType.STATUS_CHANGE,
    "interview": ActivityType.STATUS_CHANGE,
    "offer": ActivityType.STATUS_CHANGE,
    "rejected": ActivityType.STATUS_CHANGE,
    "ghosted": ActivityType.STATUS_CHANGE,
    "archived": ActivityType.STATUS_CHANGE,
}


def upsert_job(parsed_data, user, activity_type=ActivityType.EMAIL, activity_prefix=""):
    """
    Create or update a job from parsed data.

    Args:
        parsed_data: dict with keys: title, company, source, status,
                     and optional: source_url, location, salary_range,
                     notes, priority, extra
        user: Django User instance who owns the job
        activity_type: ActivityType enum value for the activity log
        activity_prefix: prefix for the activity description (e.g. "Email:", "Telegram:")

    Returns:
        tuple: (job, created: bool) or (None, False) if title is missing
    """
    title = parsed_data.get("title", "").strip()
    company = parsed_data.get("company", "").strip()
    source_name = parsed_data.get("source", "email")
    status = parsed_data.get("status", "saved")

    if not title:
        logger.warning("upsert.skipped reason=no_title data=%s", parsed_data)
        return None, False

    source, _ = Source.objects.get_or_create(name=source_name.lower())

    # Try to find existing job by title + company + source (scoped to user)
    existing = Job.objects.filter(
        user=user,
        title__iexact=title,
        company__iexact=company,
        source=source,
    ).first()

    if existing:
        old_status = existing.status
        if old_status != status:
            existing.status = status
            # Set applied_at when status changes to "applied"
            if status == "applied" and not existing.applied_at:
                existing.applied_at = timezone.now()
                logger.info("upsert.set_applied_at job_id=%s", existing.id)
            existing.save()
            Activity.objects.create(
                job=existing,
                type=activity_type,
                description=(
                    f"{activity_prefix}status changed from {old_status} to {status}"
                ),
            )
            return existing, False
        # Same status, no update needed
        return existing, False

    # Create new job
    else:
        job_kwargs = {
            "title": title,
            "company": company,
            "source": source,
            "status": status,
            "user": user,
        }
        # Set applied_at if status is "applied" on creation
        if status == "applied":
            job_kwargs["applied_at"] = timezone.now()
            logger.info(
                "upsert.created_with_applied_at title=%s company=%s", title, company
            )
        # Optional fields
        if parsed_data.get("source_url"):
            job_kwargs["source_url"] = parsed_data["source_url"]
        if parsed_data.get("location"):
            job_kwargs["location"] = parsed_data["location"]
        if parsed_data.get("salary_range"):
            job_kwargs["salary_range"] = parsed_data["salary_range"]
        if parsed_data.get("notes"):
            job_kwargs["notes"] = parsed_data["notes"]
        if parsed_data.get("priority"):
            job_kwargs["priority"] = parsed_data["priority"]
        if parsed_data.get("extra"):
            job_kwargs["extra"] = parsed_data["extra"]

        job = Job.objects.create(**job_kwargs)
        Activity.objects.create(
            job=job,
            type=activity_type,
            description=f"{activity_prefix}Created: {title} @ {company}",
        )
        logger.info(
            "upsert.created id=%s title=%s company=%s source=%s status=%s user=%s",
            job.id,
            title,
            company,
            source_name,
            status,
            user,
        )
        return job, True


def find_job_fuzzy(user, company: str, title: Optional[str] = None):
    """
    Fuzzy-match a job by company (and optionally title) for a user.
    Uses rapidfuzz for matching. Returns Job instance or None.
    """

    existing_jobs = list(Job.objects.filter(user=user).values("id", "company", "title"))
    if not existing_jobs:
        return None

    company_choices = {str(j["id"]): j["company"] for j in existing_jobs}
    match = process.extractOne(
        company, company_choices, scorer=fuzz.token_sort_ratio, score_cutoff=75
    )
    if not match:
        logger.warning("find_job_fuzzy.no_match company=%s", company)
        return None

    matched_id = match[2]

    if title:
        company_name = company_choices[matched_id]
        candidates = [j for j in existing_jobs if j["company"] == company_name]
        if len(candidates) >= 1:
            title_choices = {str(j["id"]): j["title"] for j in candidates}
            title_match = process.extractOne(
                title, title_choices, scorer=fuzz.token_sort_ratio, score_cutoff=60
            )
            if title_match:
                matched_id = title_match[2]

    logger.info(
        "find_job_fuzzy.matched id=%s company=%s title=%s", matched_id, company, title
    )
    return Job.objects.get(id=matched_id)


def add_note_to_job(job, note_text, activity_type=ActivityType.NOTE, prefix=""):
    """Add a note (Activity) to an existing job."""
    Activity.objects.create(
        job=job,
        type=activity_type,
        description=f"{prefix}{note_text}",
    )
    logger.info("add_note.created job_id=%s note_length=%d", job.id, len(note_text))
    return job


def update_job_status(
    job, new_status=None, notes=None, activity_type=ActivityType.TELEGRAM, prefix=""
):
    """Update a job's status and/or append notes. Handles applied_at logic."""
    changed = False
    old_status = job.status

    if new_status and new_status != old_status:
        job.status = new_status
        if new_status == "applied" and not job.applied_at:
            job.applied_at = timezone.now()
            logger.info("update_job_status.set_applied_at job_id=%s", job.id)
        changed = True

    if notes:
        job.notes = (job.notes or "") + f"\n{notes}"
        changed = True

    if changed:
        job.save()
        activity = ACTIVITY_TYPE_MAP.get(new_status, activity_type)
        desc_parts = []
        if new_status and new_status != old_status:
            desc_parts.append(f"status changed from {old_status} to {new_status}")
        if notes:
            desc_parts.append(f"notes updated")
        Activity.objects.create(
            job=job,
            type=activity,
            description=f"{prefix}{'; '.join(desc_parts)}",
        )
        status_changed = new_status and new_status != old_status
        logger.info(
            "update_job_status.updated job_id=%s status=%s notes=%s",
            job.id,
            f"{old_status}->{job.status}" if status_changed else old_status,
            bool(notes),
        )

    return job
