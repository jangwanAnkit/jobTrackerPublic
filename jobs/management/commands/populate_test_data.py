from django.core.management.base import BaseCommand
from jobs.models import Job, Source, Tag, Contact, JobStatus
import random
from datetime import timedelta
from django.utils import timezone


class Command(BaseCommand):
    help = "Populate database with test data"

    def add_arguments(self, parser):
        parser.add_argument(
            "--jobs",
            type=int,
            default=20,
            help="Number of jobs to create",
        )

    def handle(self, *args, **options):
        num_jobs = options["jobs"]

        sources = list(Source.objects.all())
        if not sources:
            self.stderr.write(
                self.style.ERROR("No sources found. Run seed_sources first.")
            )
            return

        tags_data = [
            "python",
            "django",
            "react",
            "typescript",
            "postgres",
            "aws",
            "docker",
            "kubernetes",
        ]
        tags = []
        for tag_name in tags_data:
            tag, _ = Tag.objects.get_or_create(name=tag_name)
            tags.append(tag)

        companies = [
            ("Stripe", "Remote"),
            ("Google", "Mountain View"),
            ("Meta", "Menlo Park"),
            ("Amazon", "Seattle"),
            ("Microsoft", "Redmond"),
            ("Apple", "Cupertino"),
            ("Netflix", "Los Gatos"),
            ("Airbnb", "San Francisco"),
            ("Uber", "San Francisco"),
            ("Lyft", "San Francisco"),
            ("Spotify", "Stockholm"),
            ("Notion", "San Francisco"),
            ("Figma", "San Francisco"),
            ("Slack", "San Francisco"),
            ("Zoom", "San Jose"),
        ]

        titles = [
            "Backend Engineer",
            "Frontend Engineer",
            "Full Stack Engineer",
            "Senior Software Engineer",
            "Staff Engineer",
            "Principal Engineer",
            "DevOps Engineer",
            "SRE",
            "Data Engineer",
            "ML Engineer",
        ]

        statuses = list(JobStatus.values)

        self.stdout.write(f"Creating {num_jobs} test jobs...")

        for i in range(num_jobs):
            company, location = random.choice(companies)
            title = random.choice(titles)
            source = random.choice(sources)
            status = random.choice(statuses)
            priority = random.randint(1, 5)

            job = Job.objects.create(
                title=title,
                company=company,
                location=location,
                source=source,
                source_url=f"https://{source.name}.com/jobs/{i}",
                status=status,
                salary_range=f"${random.randint(100, 250)}k-${random.randint(150, 350)}k",
                notes=f"Notes for {title} at {company}",
                priority=priority,
                applied_at=timezone.now() - timedelta(days=random.randint(0, 60)),
            )

            for tag in random.sample(tags, random.randint(0, 3)):
                job.tags.add(tag)

            if random.random() > 0.7:
                contact = Contact.objects.create(
                    name=f"Recruiter {i}",
                    company=company,
                    role="Recruiter",
                    email=f"recruiter{i}@{company.lower().replace(' ', '')}.com",
                )
                contact.jobs.add(job)

            self.stdout.write(f"  ✓ {title} @ {company} [{status}]")

        self.stdout.write(
            self.style.SUCCESS(f"Created {num_jobs} jobs with tags and contacts!")
        )
