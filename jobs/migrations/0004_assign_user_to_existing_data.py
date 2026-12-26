from django.db import migrations


def assign_existing_data_to_min_user(apps, schema_editor):
    """Assign all existing jobs and contacts to the user with the lowest ID."""
    User = apps.get_model("auth", "User")
    Job = apps.get_model("jobs", "Job")
    Contact = apps.get_model("jobs", "Contact")

    first_user = User.objects.order_by("id").first()
    if not first_user:
        # No users exist yet, nothing to migrate
        return

    Job.objects.filter(user__isnull=True).update(user=first_user)
    Contact.objects.filter(user__isnull=True).update(user=first_user)


def reverse_noop(apps, schema_editor):
    """No-op reverse — we can't un-assign users."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("jobs", "0003_add_user_nullable"),
    ]

    operations = [
        migrations.RunPython(assign_existing_data_to_min_user, reverse_noop),
    ]
