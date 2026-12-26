"""
Ghost Detection Management Command

Automatically marks jobs as "ghosted" after 14 days of silence.
Active jobs are those in: SAVED, APPLIED, ASSESSMENT, INTERVIEW

Usage:
    python manage.py detect_ghosts           # Dry run (no changes)
    python manage.py detect_ghosts --apply  # Actually apply changes
    python manage.py detect_ghosts --days 21  # Custom threshold (21 days)
"""

import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from jobs.models import Job, JobStatus, Activity, ActivityType
from jobs.services import update_job_status

logger = logging.getLogger(__name__)

ACTIVE_STATUSES = [
    JobStatus.SAVED,
    JobStatus.APPLIED,
    JobStatus.ASSESSMENT,
    JobStatus.INTERVIEW,
]

EXCLUDED_STATUSES = [
    JobStatus.REJECTED,
    JobStatus.GHOSTED,
    JobStatus.ARCHIVED,
    JobStatus.OFFER,
]

DEFAULT_SILENCE_DAYS = 14


class Command(BaseCommand):
    help = "Detect and mark ghosted jobs after extended silence"

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            dest="apply",
            default=False,
            help="Actually apply changes (default is dry-run)",
        )
        parser.add_argument(
            "--days",
            type=int,
            dest="days",
            default=DEFAULT_SILENCE_DAYS,
            help=f"Number of days of silence before ghosting (default: {DEFAULT_SILENCE_DAYS})",
        )
        parser.add_argument(
            "--user",
            type=int,
            dest="user_id",
            default=None,
            help="Only process jobs for a specific user ID",
        )

    def handle(self, *args, **options):
        apply = options["apply"]
        days = options["days"]
        user_id = options["user_id"]

        mode = "DRY RUN" if not apply else "APPLYING"
        self.stdout.write(f"\n{'=' * 50}")
        self.stdout.write(f"Ghost Detection ({mode})")
        self.stdout.write(f"{'=' * 50}")
        self.stdout.write(f"Threshold: {days} days of silence")
        if user_id:
            self.stdout.write(f"User filter: ID={user_id}")
        self.stdout.write("")

        jobs = Job.objects.filter(status__in=ACTIVE_STATUSES)
        if user_id:
            jobs = jobs.filter(user_id=user_id)

        latest_activity_subquery = (
            Activity.objects.filter(job=OuterRef("pk"))
            .order_by("-created_at")
            .values("created_at")[:1]
        )

        jobs = jobs.annotate(latest_activity=Subquery(latest_activity_subquery))

        threshold = timezone.now() - timedelta(days=days)
        ghosted_count = 0
        skipped_count = 0
        jobs_to_ghost = []

        for job in jobs:
            latest_activity = job.activities.order_by("-created_at").first()
            latest_at = (
                latest_activity.created_at if latest_activity else job.created_at
            )

            if latest_at < threshold:
                jobs_to_ghost.append(job)
                ghosted_count += 1
                self.stdout.write(
                    f"  [GHOST] {job.title} @ {job.company} "
                    f"(last activity: {latest_at.strftime('%Y-%m-%d')})"
                )
                logger.info(
                    "ghost_detect.job_queued job_id=%s title=%s company=%s last_activity=%s",
                    job.id,
                    job.title,
                    job.company,
                    latest_at,
                )
            else:
                skipped_count += 1

        self.stdout.write("")
        self.stdout.write(f"Summary: {ghosted_count} to ghost, {skipped_count} skipped")

        if not apply:
            self.stdout.write("")
            self.stdout.write(self.style.WARNING("DRY RUN - no changes applied"))
            self.stdout.write(
                f"Run with --apply to mark {ghosted_count} jobs as ghosted"
            )
            return

        if ghosted_count == 0:
            self.stdout.write(self.style.SUCCESS("\nNo jobs to ghost. Done."))
            return

        self.stdout.write(f"\nMarking {ghosted_count} jobs as ghosted...")
        for job in jobs_to_ghost:
            try:
                update_job_status(
                    job,
                    new_status=JobStatus.GHOSTED,
                    activity_type=ActivityType.STATUS_CHANGE,
                    prefix="Auto-ghost: ",
                )
                self.stdout.write(f"  [OK] {job.title} @ {job.company} → ghosted")
                logger.info(
                    "ghost_detect.applied job_id=%s title=%s company=%s",
                    job.id,
                    job.title,
                    job.company,
                )
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"  [FAIL] {job.title}: {e}"))
                logger.error(
                    "ghost_detect.failed job_id=%s error=%s",
                    job.id,
                    str(e),
                )

        self.stdout.write("")
        self.stdout.write(
            self.style.SUCCESS(f"Done. Marked {ghosted_count} jobs as ghosted.")
        )
        logger.info("ghost_detect.complete ghosted=%s", ghosted_count)
