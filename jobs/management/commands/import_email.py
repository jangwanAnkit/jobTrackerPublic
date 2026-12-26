from django.core.management.base import BaseCommand
from jobs.models import Job, Source, Activity, ActivityType
from jobs.email_parser import parse_job_email
import os
import re


class Command(BaseCommand):
    help = (
        "Import email files to test parsing (supports .txt, .html, or raw email files)"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "files",
            nargs="+",
            type=str,
            help="Email files to import (.txt, .html, or raw email)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Parse and show results without saving to database",
        )

    def handle(self, *args, **options):
        files = options["files"]
        dry_run = options["dry_run"]

        for file_path in files:
            if not os.path.exists(file_path):
                self.stderr.write(self.style.ERROR(f"File not found: {file_path}"))
                continue

            self.stdout.write(f"\n--- Processing: {file_path} ---")

            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()

            email_data = self._parse_file_content(file_path, content)

            result = parse_job_email(email_data)

            self.stdout.write(self.style.SUCCESS("Parsed result:"))
            self.stdout.write(f"  Title: {result.get('title')}")
            self.stdout.write(f"  Company: {result.get('company')}")
            self.stdout.write(f"  Source: {result.get('source')}")
            self.stdout.write(f"  Status: {result.get('status')}")

            if dry_run:
                self.stdout.write(self.style.WARNING("  [DRY RUN - not saved]"))
            else:
                source, _ = Source.objects.get_or_create(name=result["source"].lower())
                job, created = Job.objects.get_or_create(
                    title=result["title"],
                    company=result["company"],
                    source=source,
                    defaults={"status": result["status"]},
                )

                if created:
                    Activity.objects.create(
                        job=job,
                        type=ActivityType.EMAIL,
                        description=f"Created from imported email: {result.get('raw_subject', 'N/A')}",
                    )
                    self.stdout.write(self.style.SUCCESS(f"  Created job: {job}"))
                else:
                    self.stdout.write(f"  Job already exists: {job}")

    def _parse_file_content(self, file_path, content):
        filename = os.path.basename(file_path).lower()

        body = content
        if filename.endswith(".html") or "<html" in content.lower():
            body = re.sub(r"<[^>]+>", " ", content)
            body = re.sub(r"\s+", " ", body).strip()

        subject = "No subject"
        from_addr = "unknown@unknown.com"

        for line in content.split("\n"):
            if line.lower().startswith("subject:"):
                subject = line.split(":", 1)[1].strip()
            elif line.lower().startswith("from:"):
                from_addr = line.split(":", 1)[1].strip()

        return {
            "from": from_addr,
            "subject": subject,
            "body": body,
            "date": "",
        }
