from pydantic import BaseModel, Field
from typing import Literal, Optional
from enum import Enum


class JobStatus(str, Enum):
    """Mirror of jobs.models.JobStatus to ensure AI can set all valid statuses."""

    SAVED = "saved"
    APPLIED = "applied"
    ASSESSMENT = "assessment"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    GHOSTED = "ghosted"
    ARCHIVED = "archived"


class JobUpsertPayload(BaseModel):
    """Schema for creating or updating a job application."""

    title: str = Field(..., description="Job title / role name")
    company: str = Field(..., description="Company name")
    source: Optional[str] = Field(None, description="Where the job was found")
    status: JobStatus = Field(
        JobStatus.APPLIED, description="Current application status"
    )
    url: Optional[str] = Field(None, description="URL to the job posting")
    location: Optional[str] = Field(None, description="Job location or 'Remote'")
    salary: Optional[str] = Field(None, description="Salary range as a string")
    notes: Optional[str] = Field(None, description="Any additional notes")


class TelegramIntent(str, Enum):
    ADD_JOB = "add_job"
    ADD_NOTE = "add_note"
    UPDATE_JOB = "update_job"
    QUERY = "query"
    LIST_JOBS = "list_jobs"
    UNKNOWN = "unknown"


class IntentClassification(BaseModel):
    """Stage 1: Classify user's intent before extracting data."""

    intent: TelegramIntent
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Classification confidence"
    )
    reasoning: str = Field(
        ..., description="Brief explanation of why this intent was chosen"
    )
    target_company: Optional[str] = Field(
        None, description="Company name mentioned in message, if any"
    )
    target_title: Optional[str] = Field(
        None, description="Job title mentioned in message, if any"
    )


class NotePayload(BaseModel):
    """Data extracted when intent is add_note."""

    note_text: str = Field(..., description="The note content to add to the job")


class JobUpdatePayload(BaseModel):
    """Data extracted when intent is update_job."""

    new_status: Optional[JobStatus] = Field(None, description="New status to set")
    note_text: Optional[str] = Field(None, description="Additional notes to append")


class TelegramParseResult(BaseModel):
    """Final assembled result of the multi-stage parse pipeline."""

    intent: TelegramIntent
    confidence: float = Field(..., ge=0.0, le=1.0)
    target_company: Optional[str] = None
    target_title: Optional[str] = None
    job_data: Optional[JobUpsertPayload] = Field(
        None, description="Populated when intent is add_job"
    )
    note_data: Optional[NotePayload] = Field(
        None, description="Populated when intent is add_note"
    )
    update_data: Optional[JobUpdatePayload] = Field(
        None, description="Populated when intent is update_job"
    )
    query_text: Optional[str] = Field(
        None, description="Rephrased query when intent is query or list_jobs"
    )


class EmailParseResult(BaseModel):
    """Result of parsing a job-related email."""

    intent: Literal[
        "new_application",
        "status_update",
        "interview_invite",
        "offer",
        "rejection",
        "unrelated",
    ]
    company: Optional[str] = Field(None, description="Company name from email")
    title: Optional[str] = Field(None, description="Role title from email")
    status: Optional[JobStatus] = Field(None, description="New status if status update")
    interview_date: Optional[str] = Field(
        None, description="Interview date/time if present"
    )
    notes: Optional[str] = Field(None, description="Key info from email")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score 0-1")
