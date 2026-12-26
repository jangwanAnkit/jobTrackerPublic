"""Remove old ProcessedUpdate records from the database.

Usage:
    python manage.py cleanup_processed_updates [--max-age-hours 24] [--dry-run]
"""

from django.core.management.base import BaseCommand
from jobs.idempotency import cleanup_processed_updates


class Command(BaseCommand):
    help = "Remove old ProcessedUpdate records (DB-backed idempotency fallback)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--max-age-hours",
            type=int,
            default=24,
            help="Delete records older than this many hours (default: 24)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show how many records would be deleted without actually deleting",
        )

    def handle(self, *args, **options):
        max_age = options["max_age_hours"]
        dry_run = options["dry_run"]

        if dry_run:
            from django.utils import timezone
            from datetime import timedelta
            from jobs.models import ProcessedUpdate

            cutoff = timezone.now() - timedelta(hours=max_age)
            count = ProcessedUpdate.objects.filter(created_at__lt=cutoff).count()
            self.stdout.write(
                f"Would delete {count} ProcessedUpdate records older than {max_age} hours"
            )
        else:
            deleted = cleanup_processed_updates(max_age_hours=max_age)
            self.stdout.write(
                f"Deleted {deleted} ProcessedUpdate records older than {max_age} hours"
            )
