import json
import logging
import re
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.db.models.functions import TruncDate, ExtractWeekDay, ExtractHour
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from .forms import JobForm
from .models import Job, Activity, ActivityType, JobStatus, Source

logger = logging.getLogger(__name__)


def calculate_response_times(user_jobs):
    """Calculate average days between status transitions.

    Parses Activity records with type=status_change to find transition
    timestamps.  Returns average days for three key transitions:
      applied → first response (assessment/interview/offer/rejected)
      applied → interview
      interview → offer
    Returns 0 for any metric that has insufficient data.
    """
    RESPONSE_STATUSES = {"assessment", "interview", "offer", "rejected"}
    STATUS_RE = re.compile(
        r"Status changed from (\w+) to (\w+)", re.IGNORECASE
    )

    job_ids = list(user_jobs.values_list("id", flat=True))
    if not job_ids:
        return {
            "applied_to_response_avg": 0,
            "applied_to_interview_avg": 0,
            "interview_to_offer_avg": 0,
        }

    activities = (
        Activity.objects.filter(
            job_id__in=job_ids,
            type=ActivityType.STATUS_CHANGE,
        )
        .order_by("job_id", "created_at")
        .values("job_id", "description", "created_at")
    )

    # Group transitions by job
    job_transitions = {}  # job_id -> [(from, to, timestamp), ...]
    for act in activities:
        m = STATUS_RE.search(act["description"])
        if m:
            job_transitions.setdefault(act["job_id"], []).append(
                (m.group(1).lower(), m.group(2).lower(), act["created_at"])
            )

    applied_to_response_days = []
    applied_to_interview_days = []
    interview_to_offer_days = []

    for _job_id, transitions in job_transitions.items():
        applied_time = None
        interview_time = None
        first_response_recorded = False

        for from_s, to_s, ts in transitions:
            # Track when job entered "applied"
            if to_s == "applied" and applied_time is None:
                applied_time = ts
            # Also treat the first transition FROM applied as the applied time
            if from_s == "applied" and applied_time is None:
                applied_time = ts

            # Applied → first response
            if (
                applied_time
                and not first_response_recorded
                and to_s in RESPONSE_STATUSES
            ):
                delta = (ts - applied_time).total_seconds() / 86400
                applied_to_response_days.append(delta)
                first_response_recorded = True

            # Applied → interview
            if applied_time and to_s == "interview":
                delta = (ts - applied_time).total_seconds() / 86400
                applied_to_interview_days.append(delta)

            # Track interview timestamp
            if to_s == "interview" and interview_time is None:
                interview_time = ts

            # Interview → offer
            if interview_time and to_s == "offer":
                delta = (ts - interview_time).total_seconds() / 86400
                interview_to_offer_days.append(delta)

    def avg(lst):
        return round(sum(lst) / len(lst), 1) if lst else 0

    return {
        "applied_to_response_avg": avg(applied_to_response_days),
        "applied_to_interview_avg": avg(applied_to_interview_days),
        "interview_to_offer_avg": avg(interview_to_offer_days),
    }


@login_required
def kanban(request):
    user_jobs = Job.objects.filter(user=request.user).select_related("source")
    jobs = user_jobs.exclude(status__in=["archived"])
    columns = {}
    for status, label in JobStatus.choices:
        if status != "archived":
            columns[status] = {"label": label, "jobs": jobs.filter(status=status)}

    # Analytics data
    now = timezone.now()
    total = user_jobs.count()
    applied = user_jobs.exclude(status="saved").count()
    responded = user_jobs.filter(
        status__in=["assessment", "interview", "offer", "rejected"]
    ).count()
    interviews = user_jobs.filter(status__in=["interview", "offer"]).count()
    ghosted = user_jobs.filter(status="ghosted").count()

    response_rate = (responded / applied * 100) if applied else 0
    interview_rate = (interviews / responded * 100) if responded else 0
    ghost_rate = (ghosted / applied * 100) if applied else 0

    weeks = []
    for i in range(7, -1, -1):
        week_start = now - timedelta(weeks=i + 1)
        week_end = now - timedelta(weeks=i)
        count = user_jobs.filter(
            applied_at__gte=week_start, applied_at__lt=week_end
        ).count()
        tooltip_str = f"{week_start.strftime('%b %d')} - {(week_end - timedelta(days=1)).strftime('%b %d')}"
        weeks.append(
            {
                "label": week_start.strftime("%b %d"),
                "tooltip": tooltip_str,
                "count": count,
            }
        )

    by_source = list(
        user_jobs.values("source__name").annotate(count=Count("id")).order_by("-count")
    )

    context = {
        "columns": columns,
        "total": total,
        "applied": applied,
        "response_rate": round(response_rate, 1),
        "interview_rate": round(interview_rate, 1),
        "ghost_rate": round(ghost_rate, 1),
        "weeks_json": json.dumps(weeks),
        "by_source_json": json.dumps(by_source),
    }
    return render(request, "jobs/kanban.html", context)


@login_required
def job_list(request):
    jobs = Job.objects.filter(user=request.user).select_related("source")
    status = request.GET.get("status")
    source = request.GET.get("source")
    q = request.GET.get("q")
    if status:
        jobs = jobs.filter(status=status)
    if source:
        jobs = jobs.filter(source__name=source)
    if q:
        jobs = jobs.filter(Q(title__icontains=q) | Q(company__icontains=q))
    sources = Source.objects.all()
    context = {
        "jobs": jobs,
        "statuses": JobStatus.choices,
        "sources": sources,
        "current_status": status,
        "current_source": source,
        "current_q": q or "",
    }
    if request.htmx:
        return render(request, "jobs/partials/job_table.html", context)
    return render(request, "jobs/job_list.html", context)


@login_required
def analytics(request):
    now = timezone.now()
    user_jobs = Job.objects.filter(user=request.user)
    total = user_jobs.count()
    applied = user_jobs.exclude(status="saved").count()
    responded = user_jobs.filter(
        status__in=["assessment", "interview", "offer", "rejected"]
    ).count()
    interviews = user_jobs.filter(status__in=["interview", "offer"]).count()
    ghosted = user_jobs.filter(status="ghosted").count()

    response_rate = (responded / applied * 100) if applied else 0
    interview_rate = (interviews / responded * 100) if responded else 0
    ghost_rate = (ghosted / applied * 100) if applied else 0

    weeks = []
    for i in range(7, -1, -1):
        week_start = now - timedelta(weeks=i + 1)
        week_end = now - timedelta(weeks=i)
        count = user_jobs.filter(
            applied_at__gte=week_start, applied_at__lt=week_end
        ).count()
        tooltip_str = f"{week_start.strftime('%b %d')} - {(week_end - timedelta(days=1)).strftime('%b %d')}"
        weeks.append(
            {
                "label": week_start.strftime("%b %d"),
                "tooltip": tooltip_str,
                "count": count,
            }
        )

    by_source = list(
        user_jobs.values("source__name").annotate(count=Count("id")).order_by("-count")
    )

    # Pipeline status breakdown (exclude archived)
    pipeline = list(
        user_jobs.exclude(status="archived")
        .values("status")
        .annotate(count=Count("id"))
        .order_by("-count")
    )
    # Map status codes to labels
    status_labels = dict(JobStatus.choices)
    for item in pipeline:
        item["label"] = status_labels.get(item["status"], item["status"])

    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())
    month_start = today_start.replace(day=1)

    from django.db.models import Q

    today_count = user_jobs.filter(
        Q(applied_at__gte=today_start) | Q(created_at__gte=today_start)
    ).count()
    week_count = user_jobs.filter(
        Q(applied_at__gte=week_start) | Q(created_at__gte=week_start)
    ).count()
    month_count = user_jobs.filter(
        Q(applied_at__gte=month_start) | Q(created_at__gte=month_start)
    ).count()

    # Monthly timeline (last 90 days, daily buckets)
    timeline_start = now - timedelta(days=90)
    timeline = list(
        user_jobs.filter(
            Q(applied_at__gte=timeline_start) | Q(created_at__gte=timeline_start)
        )
        .annotate(date=TruncDate("applied_at"))
        .values("date")
        .annotate(count=Count("id"))
        .order_by("date")
    )
    # Fill in missing dates with 0
    date_counts = {item["date"]: item["count"] for item in timeline if item["date"]}
    filled_timeline = []
    current = timeline_start.date()
    end_date = now.date()
    while current <= end_date:
        filled_timeline.append(
            {"date": current.isoformat(), "count": date_counts.get(current, 0)}
        )
        current += timedelta(days=1)

    # Velocity trend (rolling 7-day average over last 60 days)
    velocity_start = now - timedelta(days=60)
    daily_counts = list(
        user_jobs.filter(
            Q(applied_at__gte=velocity_start) | Q(created_at__gte=velocity_start)
        )
        .annotate(date=TruncDate("applied_at"))
        .values("date")
        .annotate(count=Count("id"))
    )
    date_count_map = {
        item["date"]: item["count"] for item in daily_counts if item["date"]
    }

    velocity = []
    current = velocity_start.date()
    window = []
    while current <= now.date():
        window.append(date_count_map.get(current, 0))
        if len(window) > 7:
            window.pop(0)
        velocity.append(
            {"date": current.isoformat(), "rolling_7d": sum(window) / len(window)}
        )
        current += timedelta(days=1)

    # Activity heatmap (day of week × hour of day)
    heatmap_data = list(
        user_jobs.filter(applied_at__isnull=False)
        .annotate(day=ExtractWeekDay("applied_at"), hour=ExtractHour("applied_at"))
        .values("day", "hour")
        .annotate(count=Count("id"))
    )

    # Build nested dict: {day_name: {hour: count}} for the JS heatmap renderer
    day_names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    heatmap = {}
    for day in range(1, 8):  # 1=Sunday in Django
        day_name = day_names[day - 1]
        heatmap[day_name] = {}
        for hour in range(24):
            count = next(
                (
                    item["count"]
                    for item in heatmap_data
                    if item["day"] == day and item["hour"] == hour
                ),
                0,
            )
            heatmap[day_name][hour] = count

    context = {
        "total": total,
        "applied": applied,
        "response_rate": round(response_rate, 1),
        "interview_rate": round(interview_rate, 1),
        "ghost_rate": round(ghost_rate, 1),
        "weeks_json": json.dumps(weeks),
        "by_source_json": json.dumps(by_source),
        "pipeline_json": json.dumps(pipeline),
        "today_count": today_count,
        "week_count": week_count,
        "month_count": month_count,
        "timeline_json": json.dumps(filled_timeline),
        "velocity_json": json.dumps(velocity),
        "heatmap_json": json.dumps(heatmap),
    }

    response_times = calculate_response_times(user_jobs)
    context["response_times_json"] = json.dumps(response_times)

    return render(request, "analytics/dashboard.html", context)


@login_required
def job_create(request):
    if request.method == "POST":
        form = JobForm(request.POST)
        if form.is_valid():
            job = form.save(commit=False)
            job.user = request.user
            job.save()
            form.save_m2m()
            Activity.objects.create(
                job=job,
                type=ActivityType.STATUS_CHANGE,
                description=f"Job created with status: {job.status}",
            )
            logger.info(
                "job.created title=%s company=%s status=%s source=%s user=%s",
                job.title,
                job.company,
                job.status,
                job.source,
                request.user,
            )
            return redirect("job_detail", pk=job.pk)
        else:
            logger.warning("job.create_failed errors=%s", form.errors.as_text())
    else:
        form = JobForm()
    return render(request, "jobs/job_form.html", {"form": form})


@login_required
def job_detail(request, pk):
    job = get_object_or_404(
        Job.objects.filter(user=request.user).prefetch_related(
            "activities", "tags", "contacts"
        ),
        pk=pk,
    )
    return render(request, "jobs/job_detail.html", {"job": job})


@login_required
def job_add_note(request, pk):
    job = get_object_or_404(Job, pk=pk, user=request.user)
    if request.method == "POST":
        description = request.POST.get("description", "").strip()
        if description:
            Activity.objects.create(
                job=job, type=ActivityType.NOTE, description=description
            )
            logger.info("job.note_added job=%s note_length=%d", job, len(description))
    activities = job.activities.all()
    return render(
        request, "jobs/partials/activity_list.html", {"activities": activities}
    )


@login_required
def job_edit(request, pk):
    job = get_object_or_404(Job, pk=pk, user=request.user)
    old_status = job.status
    if request.method == "POST":
        form = JobForm(request.POST, instance=job)
        if form.is_valid():
            job = form.save()
            if old_status != job.status:
                Activity.objects.create(
                    job=job,
                    type=ActivityType.STATUS_CHANGE,
                    description=f"Status changed from {old_status} to {job.status}",
                )
                logger.info(
                    "job.status_changed job=%s from=%s to=%s",
                    job,
                    old_status,
                    job.status,
                )
            else:
                logger.info("job.updated job=%s", job)
            return redirect("job_detail", pk=job.pk)
        else:
            logger.warning(
                "job.edit_failed job=%s errors=%s", pk, form.errors.as_text()
            )
    else:
        form = JobForm(instance=job)
    return render(request, "jobs/job_edit.html", {"form": form, "job": job})
