from django.urls import path

from . import views, views_api

urlpatterns = [
    path("", views.kanban, name="kanban"),
    path("list/", views.job_list, name="job_list"),
    path("analytics/", views.analytics, name="analytics"),
    path("add/", views.job_create, name="job_create"),
    path("job/<uuid:pk>/", views.job_detail, name="job_detail"),
    path("job/<uuid:pk>/edit/", views.job_edit, name="job_edit"),
    path("job/<uuid:pk>/note/", views.job_add_note, name="job_add_note"),
    path("api/ai/command/", views_api.ai_command, name="ai_command"),
    path("api/ai/execute/", views_api.ai_execute, name="ai_execute"),
]
