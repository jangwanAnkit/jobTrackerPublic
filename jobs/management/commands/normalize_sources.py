"""Merge case-duplicate sources and normalize all names to lowercase.

For each group of sources with the same lowercase name (e.g. "Instahyre" and
"instahyre"), keeps the first one and reassigns all jobs from duplicates to
it, then deletes the duplicates.

Usage:
    python manage.py normalize_sources [--dry-run]
"""

from django.core.management.base import BaseCommand

from jobs.models import Job, Source


class Command(BaseCommand):
    help = "Merge case-duplicate sources and normalize all names to lowercase"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would happen without making changes",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]

        sources = list(Source.objects.order_by("name"))
        groups: dict[str, list[Source]] = {}
        for src in sources:
            key = src.name.lower()
            groups.setdefault(key, []).append(src)

        for key, group in groups.items():
            if len(group) == 1:
                src = group[0]
                if src.name != src.name.lower():
                    if dry_run:
                        self.stdout.write(
                            f"  Would rename: {src.name!r} -> {src.name.lower()!r}"
                        )
                    else:
                        src.name = src.name.lower()
                        src.save()
                        self.stdout.write(
                            f"  Renamed: {src.name!r} -> {src.name.lower()!r}"
                        )
                continue

            keeper = group[0]
            if keeper.name != keeper.name.lower():
                if not dry_run:
                    keeper.name = keeper.name.lower()
                    keeper.save()

            jobs_moved = 0
            for dup in group[1:]:
                dup_jobs = Job.objects.filter(source=dup).count()
                jobs_moved += dup_jobs

                if not dry_run:
                    Job.objects.filter(source=dup).update(source=keeper)
                    dup.delete()

                self.stdout.write(
                    f"  Merge: {dup.name!r} ({dup_jobs} jobs) -> {keeper.name!r}"
                )

            if not dry_run and keeper.name != keeper.name.lower():
                keeper.name = keeper.name.lower()
                keeper.save()

            self.stdout.write(
                f"  {'Would merge' if dry_run else 'Merged'} {len(group) - 1} duplicate(s)"
                f" for '{key}' ({jobs_moved} jobs total)"
            )

        for src in Source.objects.all():
            if src.name != src.name.lower():
                if dry_run:
                    self.stdout.write(
                        f"  Would normalize: {src.name!r} -> {src.name.lower()!r}"
                    )
                else:
                    src.name = src.name.lower()
                    src.save()

        self.stdout.write(
            self.style.SUCCESS(
                "Dry run complete - no changes made." if dry_run else "Done."
            )
        )
