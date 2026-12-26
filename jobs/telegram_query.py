import logging
from typing import Optional
from pydantic import BaseModel, Field
from jobs.models import Job

logger = logging.getLogger(__name__)


class QueryParameters(BaseModel):
    """Structured parameters extracted from natural language query."""

    company_filter: Optional[str] = Field(None, description="Filter by company name")
    status_filter: Optional[str] = Field(None, description="Filter by status")
    limit: int = Field(5, ge=1, le=20, description="Max results")
    order_by: str = Field("updated_at", description="Sort field")
    summary_request: str = Field(..., description="User's question rephrased")


def handle_nlp_query(query_text: str, user, instructor_client, model: str) -> str:
    """
    Handle read-only NLP query from Telegram.
    Never writes to database.
    """
    logger.info("telegram.query.start user=%s query=%s", user.email, query_text[:100])

    # Step 1: Extract structured query parameters
    try:
        params = instructor_client.chat.completions.create(
            model=model,
            response_model=QueryParameters,
            messages=[
                {
                    "role": "system",
                    "content": "Extract database query parameters from the user's question.",
                },
                {"role": "user", "content": query_text},
            ],
            max_retries=2,
        )
        logger.info(
            "telegram.query.parsed company=%s status=%s limit=%d",
            params.company_filter,
            params.status_filter,
            params.limit,
        )
    except Exception as e:
        logger.error("telegram.query.extract_failed error=%s", e)
        return f"⚠️ Query failed: {e}"

    # Step 2: Execute ORM query (read-only)
    qs = Job.objects.filter(user=user)

    if params.company_filter:
        qs = qs.filter(company__icontains=params.company_filter)
    if params.status_filter:
        qs = qs.filter(status__iexact=params.status_filter)

    valid_order_fields = {
        "updated_at",
        "created_at",
        "company",
        "title",
        "-updated_at",
        "-created_at",
    }
    order_field = (
        params.order_by if params.order_by in valid_order_fields else "-updated_at"
    )
    qs = qs.order_by(order_field)[: params.limit]

    jobs = list(qs.values("title", "company", "status", "updated_at", "notes"))
    logger.info("telegram.query.results count=%d", len(jobs))

    if not jobs:
        return "No applications found matching your query."

    # Step 3: Format results (NOTE: "saved" not "wishlist")
    lines = [f"📋 *{params.summary_request}*\n"]
    status_emoji_map = {
        "saved": "⭐",
        "applied": "📤",
        "assessment": "📝",
        "interview": "🗓️",
        "offer": "🎉",
        "rejected": "❌",
        "ghosted": "👻",
        "archived": "📦",
    }
    for job in jobs:
        status_emoji = status_emoji_map.get(job["status"], "•")
        lines.append(
            f"{status_emoji} *{job['title']}* @ {job['company']}\n"
            f"   Status: `{job['status']}` | Updated: {job['updated_at'].strftime('%d %b')}"
        )
        if job.get("notes"):
            lines.append(f"   _{job['notes'][:80]}_")

    return "\n".join(lines)
