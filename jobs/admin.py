from django.contrib import admin
from .models import Job, Activity, Contact, Tag, Source, ProcessedUpdate


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = [
        "title",
        "company",
        "status",
        "source",
        "priority",
        "applied_at",
        "updated_at",
    ]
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


@admin.register(ProcessedUpdate)
class ProcessedUpdateAdmin(admin.ModelAdmin):
    list_display = ["update_id", "source", "created_at"]
    search_fields = ["update_id"]
    list_filter = ["source"]
