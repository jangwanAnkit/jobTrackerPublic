from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .api_views import JobViewSet, TagViewSet, SourceViewSet
from .telegram_views import telegram_webhook

router = DefaultRouter()
router.register(r"jobs", JobViewSet, basename="job")
router.register(r"tags", TagViewSet)
router.register(r"sources", SourceViewSet)

urlpatterns = [
    path("", include(router.urls)),
    path("telegram/webhook/", telegram_webhook, name="telegram_webhook"),
]
