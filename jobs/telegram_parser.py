import json
import re
from html.parser import HTMLParser

from jobs.email_parser import parse_job_email


class _HTMLTextExtractor(HTMLParser):
    """Strip HTML tags and extract plain text."""

    def __init__(self):
        super().__init__()
        self._text = []

    def handle_data(self, data):
        self._text.append(data)

    def get_text(self):
        return " ".join(self._text)


HELP_TEXT = """🤖 *JobTracker Bot — Usage*

*1\\. Get Active Jobs*
Send `/list` to view your active applications\\.
Or send `/ask What am I interviewing for?` to query via AI\\.

*2\\. Structured JSON*
Paste a JSON object:
```
{"title": "SDE", "company": "Google", "source": "linkedin", "status": "applied"}
```

*2\\. /add command*
```
/add
title: Backend Engineer
company: Stripe
source: linkedin
status: applied
location: Remote
salary: 30-50L
notes: Referred by John
priority: 4
```

*3\\. /email\\_txt — paste plain text email*
```
/email_txt
From: no-reply@wellfound.com
Subject: Your application to SDE at Google
Body: You applied to SDE at Google on Wellfound.
```

*4\\. /email\\_html — paste HTML email*
```
/email_html
<html>...email HTML content...</html>
```

Only `title` and `company` are required for /add and JSON\\. All other fields have defaults\\.
"""

# Valid fields for structured input
VALID_FIELDS = {
    "title",
    "company",
    "source",
    "url",
    "source_url",
    "status",
    "location",
    "salary",
    "salary_range",
    "notes",
    "priority",
}


def parse_telegram_message(text):
    """
    Parse a Telegram message into job data.

    Returns dict with:
        mode: "json" | "add" | "email_txt" | "email_html" | "help" | "error"
        data: parsed job data dict (for json/add/email modes)
        message: error or help message string (for error/help modes)
    """
    text = text.strip()

    if not text:
        return {"mode": "error", "message": "Empty message. Send /help for usage."}

    # /help command
    if text.lower().startswith("/help") or text.lower().startswith("/start"):
        return {"mode": "help", "message": HELP_TEXT}

    # /list command
    if text.lower().strip() == "/list":
        return {"mode": "list", "data": {}, "message": ""}

    # /email_txt command
    if text.lower().startswith("/email_txt"):
        content = text[len("/email_txt") :].strip()
        if not content:
            return {
                "mode": "error",
                "message": "No email content provided after /email_txt",
            }
        return _parse_email_text(content)

    # /email_html command
    if text.lower().startswith("/email_html"):
        content = text[len("/email_html") :].strip()
        if not content:
            return {
                "mode": "error",
                "message": "No HTML content provided after /email_html",
            }
        return _parse_email_html(content)

    # /add command with key:value pairs
    if text.lower().startswith("/add"):
        content = text[len("/add") :].strip()
        if not content:
            return {
                "mode": "error",
                "message": "No fields provided after /add. Send /help for usage.",
            }
        return _parse_key_value(content)

    # Try JSON auto-detection
    if text.lstrip().startswith("{"):
        return _parse_json(text)

    # Unknown format - pass to AI layer for freeform parsing
    return {
        "mode": "freeform",
        "data": {},
        "message": "",
    }


def _parse_json(text):
    """Parse a JSON object into job data."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return {"mode": "error", "message": f"Invalid JSON: {e}"}

    if not isinstance(data, dict):
        return {"mode": "error", "message": "JSON must be an object, not a list."}

    return _validate_and_normalize(data, mode="json")


def _parse_key_value(text):
    """Parse key: value lines into job data."""
    data = {}
    for line in text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        match = re.match(r"^(\w+)\s*:\s*(.+)$", line)
        if match:
            key = match.group(1).lower().strip()
            value = match.group(2).strip()
            data[key] = value
        # Skip lines that don't match key: value format

    if not data:
        return {
            "mode": "error",
            "message": "No valid key: value pairs found. Send /help for usage.",
        }

    return _validate_and_normalize(data, mode="add")


def _parse_email_text(text):
    """Parse plain text email into job data using existing email parser."""
    # Try to extract From/Subject/Body from structured format
    from_addr = ""
    subject = ""
    body_lines = []
    in_body = False

    for line in text.splitlines():
        line_stripped = line.strip()
        if not in_body:
            if line_stripped.lower().startswith("from:"):
                from_addr = line_stripped[5:].strip()
            elif line_stripped.lower().startswith("subject:"):
                subject = line_stripped[8:].strip()
            elif line_stripped.lower().startswith("body:"):
                body_lines.append(line_stripped[5:].strip())
                in_body = True
            elif from_addr or subject:
                # Once we've seen headers, remaining text is body
                body_lines.append(line_stripped)
                in_body = True
        else:
            body_lines.append(line)

    # If no structured format detected, treat entire text as body
    if not from_addr and not subject:
        body_lines = text.splitlines()

    body = "\n".join(body_lines).strip()

    email_data = {
        "from": from_addr,
        "subject": subject
        or body[:100],  # use first 100 chars of body as subject fallback
        "body": body,
    }

    parsed = parse_job_email(email_data)
    return {
        "mode": "email_txt",
        "data": {
            "title": parsed["title"],
            "company": parsed["company"],
            "source": parsed["source"],
            "status": parsed["status"],
            "extra": {"raw_email_subject": parsed.get("raw_subject", subject)},
        },
    }


def _parse_email_html(text):
    """Parse HTML email into plain text, then parse as email."""
    extractor = _HTMLTextExtractor()
    try:
        extractor.feed(text)
        plain_text = extractor.get_text()
    except Exception:
        plain_text = re.sub(r"<[^>]+>", " ", text)  # fallback: strip tags with regex

    result = _parse_email_text(plain_text)
    if result["mode"] == "email_txt":
        result["mode"] = "email_html"
    return result


def _validate_and_normalize(data, mode="json"):
    """Validate required fields and normalize into standard job data format."""
    title = str(data.get("title", "")).strip()
    company = str(data.get("company", "")).strip()

    if not title or not company:
        return {
            "mode": "error",
            "message": '"title" and "company" are required fields.',
        }

    normalized = {
        "title": title,
        "company": company,
        "source": str(data.get("source", "telegram")).strip().lower(),
        "status": str(data.get("status", "saved")).strip().lower(),
    }

    # Optional fields
    url = data.get("url") or data.get("source_url")
    if url:
        normalized["source_url"] = str(url).strip()

    location = data.get("location")
    if location:
        normalized["location"] = str(location).strip()

    salary = data.get("salary") or data.get("salary_range")
    if salary:
        normalized["salary_range"] = str(salary).strip()

    notes = data.get("notes")
    if notes:
        normalized["notes"] = str(notes).strip()

    priority = data.get("priority")
    if priority is not None:
        try:
            normalized["priority"] = int(priority)
        except (ValueError, TypeError):
            pass

    return {"mode": mode, "data": normalized}
