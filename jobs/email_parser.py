import logging
import re

logger = logging.getLogger(__name__)

SOURCE_MAP = {
    "wellfound.com": "wellfound",
    "angel.co": "wellfound",
    "linkedin.com": "linkedin",
    "instahyre.com": "instahyre",
    "naukri.com": "naukri",
}

SUBJECT_PATTERNS_TITLE_COMPANY = [
    (r"application to (.+?) at (.+)", 0, 1),
    (r"application received.*?:\s*(.+?) at (.+)", 0, 1),
    (r"applied for (.+?) at (.+)", 0, 1),
]

SUBJECT_PATTERNS_COMPANY_ONLY = [
    r"application.*sent to (.+)",
    r"thanks for applying.*?[-–:]\s*(.+)",
]

STATUS_KEYWORDS = {
    "interview": [
        "interview scheduled",
        "interview invitation",
        "schedule your interview",
    ],
    "rejected": ["we regret", "not moving forward", "unfortunately", "we will not be"],
    "assessment": ["assessment", "coding challenge", "take-home", "online test"],
    "offer": ["offer letter", "we are pleased to offer"],
    "applied": [
        "application received",
        "application was sent",
        "you applied",
        "thanks for applying",
    ],
}


def detect_source(from_address):
    from_lower = from_address.lower()
    for domain, source in SOURCE_MAP.items():
        if domain in from_lower:
            return source
    return "email"


def detect_status(subject, body):
    text = f"{subject} {body}".lower()
    for status, keywords in STATUS_KEYWORDS.items():
        for keyword in keywords:
            if keyword in text:
                return status
    return "applied"


def extract_title_company(subject):
    for pattern, title_idx, company_idx in SUBJECT_PATTERNS_TITLE_COMPANY:
        match = re.search(pattern, subject, re.IGNORECASE)
        if match:
            groups = match.groups()
            if len(groups) >= 2:
                return groups[title_idx].strip(), groups[company_idx].strip()

    for pattern in SUBJECT_PATTERNS_COMPANY_ONLY:
        match = re.search(pattern, subject, re.IGNORECASE)
        if match:
            return "", match.group(1).strip()

    return subject.strip(), ""


def parse_job_email(email_data):
    from_addr = email_data.get("from", "")
    subject = email_data.get("subject", "")
    body = email_data.get("body", "")
    date = email_data.get("date", "")

    source = detect_source(from_addr)
    status = detect_status(subject, body)
    title, company = extract_title_company(subject)

    logger.debug("email.parsed title=%s company=%s source=%s status=%s from=%s",
                  title, company, source, status, from_addr)

    return {
        "title": title,
        "company": company,
        "source": source,
        "status": status,
        "raw_subject": subject,
        "raw_from": from_addr,
        "date": date,
    }
