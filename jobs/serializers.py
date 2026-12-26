from rest_framework import serializers
from .models import Job, Activity, Contact, Tag, Source


class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ["id", "name"]


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "name"]


class ActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Activity
        fields = ["id", "job", "type", "description", "created_at"]
        read_only_fields = ["id", "created_at"]


class JobSerializer(serializers.ModelSerializer):
    tags = TagSerializer(many=True, read_only=True)
    source_name = serializers.CharField(source="source.name", read_only=True)

    class Meta:
        model = Job
        fields = [
            "id", "title", "company", "location", "source", "source_name",
            "source_url", "status", "salary_range", "notes", "priority",
            "applied_at", "last_activity_at", "tags", "extra",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "last_activity_at"]


class JobCreateSerializer(serializers.ModelSerializer):
    tags = serializers.SlugRelatedField(
        many=True, slug_field="name", queryset=Tag.objects.all(), required=False
    )

    class Meta:
        model = Job
        fields = [
            "title", "company", "location", "source", "source_url",
            "status", "salary_range", "notes", "priority", "applied_at",
            "tags", "extra",
        ]


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = ["id", "name", "company", "role", "email", "jobs"]
