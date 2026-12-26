import re
import logging
from email import message_from_bytes
from typing import Optional, Tuple
from bs4 import BeautifulSoup
from rapidfuzz import fuzz, process

from .ai_schemas import EmailParseResult, JobStatus

logger = logging.getLogger(__name__)


def extract_email_text(raw_email_bytes: bytes) -> Tuple[str, str]:
    """Extract clean (subject, body_text) from raw email bytes."""
    msg = message_from_bytes(raw_email_bytes)
    subject = msg.get("Subject", "")

    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype == "text/plain":
                body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                break
            elif ctype == "text/html" and not body:
                html = part.get_payload(decode=True).decode("utf-8", errors="replace")
                soup = BeautifulSoup(html, "html.parser")
                for tag in soup(["script", "style", "img", "head", "meta", "link"]):
                    tag.decompose()
                body = soup.get_text(separator=" ", strip=True)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            body = payload.decode("utf-8", errors="replace")

    body = re.sub(r"\s+", " ", body).strip()
    words = body.split()
    if len(words) > 1500:
        body = " ".join(words[:1500]) + "..."

    return subject.strip(), body


CLASSIFICATION_PROMPT = """You are parsing a job application related email.

Extract:
- intent: new_application, status_update, interview_invite, offer, rejection, or unrelated
- company: company name
- title: job title
- status: the new JobStatus value
- interview_date: any interview date/time
- notes: key details worth saving
- confidence: 0.0-1.0 how confident you are

Rules:
- "We received your application" → new_application, status=applied
- "We'd like to schedule" → interview_invite, status=interview
- "We've decided to move forward with other candidates" → rejection, status=rejected
- "We're pleased to offer" → offer, status=offer
- Job board digests → unrelated"""


def parse_email_with_ai(
    subject: str, body: str, instructor_client, model: str
) -> EmailParseResult:
    """Classify and extract structured data from a job email."""
    content = f"Subject: {subject}\n\nBody:\n{body}"

    result = instructor_client.chat.completions.create(
        model=model,
        response_model=EmailParseResult,
        messages=[
            {"role": "system", "content": CLASSIFICATION_PROMPT},
            {"role": "user", "content": content},
        ],
        max_retries=2,
    )
    return result


def find_matching_job(company: str, title: Optional[str], user) -> Optional[object]:
    """Fuzzy-match company name against existing Job records."""
    from jobs.models import Job

    existing_jobs = Job.objects.filter(user=user).values(
        "id", "company", "title", "status"
    )
    if not existing_jobs:
        return None

    company_choices = {str(j["id"]): j["company"] for j in existing_jobs}
    match = process.extractOne(
        company, company_choices, scorer=fuzz.token_sort_ratio, score_cutoff=80
    )

    if not match:
        return None

    matched_id = match[2]

    if title:
        company_name = company_choices[matched_id]
        candidates = [j for j in existing_jobs if j["company"] == company_name]
        if len(candidates) > 1:
            title_choices = {str(j["id"]): j["title"] for j in candidates}
            title_match = process.extractOne(
                title, title_choices, scorer=fuzz.token_sort_ratio, score_cutoff=70
            )
            if title_match:
                matched_id = title_match[2]

    return Job.objects.get(id=matched_id)
