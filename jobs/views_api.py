"""API endpoints for AI command processing."""

import logging

import openai
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from jobs import services
from jobs.ai_service import parse_command
from jobs.models import Job

logger = logging.getLogger(__name__)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def ai_command(request):
    """
    Parse an AI command message.

    POST body: {"message": "Applied to SRE at Google"}
    Returns: Parsed intent and extracted data
    """
    message = request.data.get("message")

    if not message:
        return Response(
            {"status": "error", "message": "message is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        result = parse_command(message, request.user)
    except openai.APITimeoutError:
        logger.error(
            "ai_command.timeout user=%s message=%s", request.user, message[:50]
        )
        return Response(
            {
                "status": "error",
                "message": "AI service timed out. Please try again.",
            },
            status=status.HTTP_504_GATEWAY_TIMEOUT,
        )
    except openai.RateLimitError:
        logger.error(
            "ai_command.rate_limited user=%s message=%s", request.user, message[:50]
        )
        return Response(
            {
                "status": "error",
                "message": "AI service is busy. Please try again in a moment.",
            },
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    except Exception as e:
        logger.error("ai_command.error user=%s error=%s", request.user, e)
        return Response(
            {"status": "error", "message": f"Failed to process command: {e}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    return Response(result, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def ai_execute(request):
    """
    Execute an AI-parsed command.

    POST body: {"intent": "add_job", "data": {...}, "job_id": "..."}
    Handles: add_job, add_note, update_job
    Returns: Success/error JSON
    """
    intent = request.data.get("intent")
    data = request.data.get("data", {})
    job_id = request.data.get("job_id")

    if not intent:
        return Response(
            {"status": "error", "message": "intent is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    valid_intents = ["add_job", "add_note", "update_job"]
    if intent not in valid_intents:
        return Response(
            {
                "status": "error",
                "message": f"Invalid intent. Must be one of: {valid_intents}",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        if intent == "add_job":
            job, created = services.upsert_job(
                data,
                request.user,
                activity_type=services.ActivityType.TELEGRAM,
                activity_prefix="AI: ",
            )
            if job is None:
                return Response(
                    {
                        "status": "error",
                        "message": "Failed to create job. Title is required.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                {
                    "status": "success",
                    "action": "add_job",
                    "job_id": str(job.id),
                    "created": created,
                    "title": job.title,
                    "company": job.company,
                },
                status=status.HTTP_200_OK,
            )

        elif intent == "add_note":
            if not job_id:
                return Response(
                    {
                        "status": "error",
                        "message": "job_id is required for add_note intent",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                job = Job.objects.get(id=job_id, user=request.user)
            except (Job.DoesNotExist, ValidationError):
                return Response(
                    {"status": "error", "message": f"Job not found: {job_id}"},
                    status=status.HTTP_404_NOT_FOUND,
                )
            note_text = data.get("note_text", "")
            services.add_note_to_job(
                job, note_text, activity_type=services.ActivityType.NOTE, prefix="AI: "
            )
            return Response(
                {
                    "status": "success",
                    "action": "add_note",
                    "job_id": str(job.id),
                    "job_title": job.title,
                    "job_company": job.company,
                },
                status=status.HTTP_200_OK,
            )

        elif intent == "update_job":
            if not job_id:
                return Response(
                    {
                        "status": "error",
                        "message": "job_id is required for update_job intent",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                job = Job.objects.get(id=job_id, user=request.user)
            except (Job.DoesNotExist, ValidationError):
                return Response(
                    {"status": "error", "message": f"Job not found: {job_id}"},
                    status=status.HTTP_404_NOT_FOUND,
                )
            new_status = data.get("new_status")
            note_text = data.get("note_text")
            services.update_job_status(
                job,
                new_status=new_status,
                notes=note_text,
                activity_type=services.ActivityType.TELEGRAM,
                prefix="AI: ",
            )
            return Response(
                {
                    "status": "success",
                    "action": "update_job",
                    "job_id": str(job.id),
                    "job_title": job.title,
                    "job_company": job.company,
                    "new_status": new_status,
                },
                status=status.HTTP_200_OK,
            )

    except Exception as e:
        logger.error(
            "ai_execute.failed intent=%s error=%s user=%s", intent, e, request.user
        )
        return Response(
            {"status": "error", "message": f"Failed to execute command: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
