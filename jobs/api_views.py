import logging

from rest_framework import viewsets, permissions
from .models import Job, Activity, Contact, Tag, Source
from .serializers import (
    JobSerializer, JobCreateSerializer, ActivitySerializer,
    ContactSerializer, TagSerializer, SourceSerializer,
)

logger = logging.getLogger(__name__)


class JobViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Job.objects.filter(user=self.request.user).select_related("source").prefetch_related("tags")

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return JobCreateSerializer
        return JobSerializer

    def perform_create(self, serializer):
        job = serializer.save(user=self.request.user)
        logger.info("api.job.created id=%s title=%s company=%s user=%s", job.id, job.title, job.company, self.request.user)

    def perform_update(self, serializer):
        job = serializer.save()
        logger.info("api.job.updated id=%s title=%s status=%s", job.id, job.title, job.status)

    def perform_destroy(self, instance):
        logger.info("api.job.deleted id=%s title=%s company=%s", instance.id, instance.title, instance.company)
        instance.delete()


class ActivityViewSet(viewsets.ModelViewSet):
    serializer_class = ActivitySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Activity.objects.filter(job_id=self.kwargs.get("job_pk"))


class TagViewSet(viewsets.ModelViewSet):
    queryset = Tag.objects.all()
    serializer_class = TagSerializer
    permission_classes = [permissions.IsAuthenticated]


class SourceViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Source.objects.all()
    serializer_class = SourceSerializer
    permission_classes = [permissions.IsAuthenticated]
