from django.core.management.base import BaseCommand
from jobs.models import Source


class Command(BaseCommand):
    help = "Seed default job sources"

    def handle(self, *args, **options):
        sources = ["wellfound", "linkedin", "instahyre", "naukri", "email", "telegram", "manual", "referral", "other"]
        for name in sources:
            Source.objects.get_or_create(name=name)
            self.stdout.write(f"  ✓ {name}")
        self.stdout.write(self.style.SUCCESS("Sources seeded."))
