import imaplib
import email
import logging
from email.header import decode_header
from django.core.management.base import BaseCommand
from django.conf import settings
from jobs.models import Activity, ActivityType
from jobs.email_parser import parse_job_email
from jobs.services import upsert_job, update_job_status
from jobs.llm_client import get_default_client
from jobs.email_ai import parse_email_with_ai, find_matching_job

logger = logging.getLogger(__name__)


def _get_email_user():
    """Resolve the Django user for email-ingested jobs."""
    from django.contrib.auth import get_user_model

    User = get_user_model()
    email = getattr(settings, "EMAIL_HOST_USER", "")
    if email:
        user = User.objects.filter(email=email).first()
        if user:
            return user
    return User.objects.order_by("id").first()


class Command(BaseCommand):
    help = "Fetch and process forwarded job emails from mailbox"

    def handle(self, *args, **options):
        required = ["EMAIL_HOST", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD"]
        missing = [k for k in required if not getattr(settings, k, None)]
        if missing:
            self.stderr.write(f"Missing settings: {', '.join(missing)}")
            logger.error("email.config_missing settings=%s", ", ".join(missing))
            return

        host = settings.EMAIL_HOST
        user = settings.EMAIL_HOST_USER
        password = settings.EMAIL_HOST_PASSWORD

        try:
            mail = imaplib.IMAP4_SSL(host)
            mail.login(user, password)
            mail.select("INBOX")
        except Exception as e:
            self.stderr.write(f"IMAP connection failed: {e}")
            logger.error("email.imap_failed error=%s", e)
            return

        try:
            status, messages = mail.search(None, "UNSEEN")
            if status != "OK":
                self.stdout.write("No messages found.")
                logger.info("email.no_messages")
                mail.logout()
                return

            for num in messages[0].split():
                status, data = mail.fetch(num, "(RFC822)")
                if status != "OK":
                    continue

                msg = email.message_from_bytes(data[0][1])
                subject = self._decode_header(msg["Subject"])
                from_addr = self._decode_header(msg["From"])
                date = msg["Date"]

                body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            body = part.get_payload(decode=True).decode(
                                errors="replace"
                            )
                            break
                else:
                    body = msg.get_payload(decode=True).decode(errors="replace")

                email_data = {
                    "from": from_addr,
                    "subject": subject,
                    "body": body,
                    "date": date,
                }

                parsed = parse_job_email(email_data)

                if not parsed.get("title"):
                    if getattr(settings, "AI_ENABLED", False) and settings.AI_API_KEY:
                        try:
                            client = get_default_client()
                            model = getattr(settings, "AI_MODEL", "gpt-4o-mini")
                            subject = email_data.get("subject", "")
                            body = email_data.get("body", "")
                            ai_result = parse_email_with_ai(
                                subject, body, client, model
                            )

                            confidence_threshold = getattr(
                                settings, "EMAIL_AI_CONFIDENCE_THRESHOLD", 0.6
                            )

                            if (
                                ai_result.confidence >= confidence_threshold
                                and ai_result.intent != "unrelated"
                            ):
                                if (
                                    ai_result.intent == "new_application"
                                    and ai_result.company
                                    and ai_result.title
                                ):
                                    parsed = {
                                        "title": ai_result.title,
                                        "company": ai_result.company,
                                        "source": "email",
                                        "status": ai_result.status.value
                                        if ai_result.status
                                        else "applied",
                                        "notes": ai_result.notes,
                                    }
                                    self.stdout.write(
                                        f"  [AI] Parsed via AI: {ai_result.title} @ {ai_result.company}"
                                    )
                                elif ai_result.intent in (
                                    "status_update",
                                    "interview_invite",
                                    "offer",
                                    "rejection",
                                ):
                                    user = _get_email_user()
                                    if user:
                                        job = find_matching_job(
                                            ai_result.company or "",
                                            ai_result.title or "",
                                            user,
                                        )
                                        if job:
                                            intent_to_status = {
                                                "interview_invite": "interview",
                                                "offer": "offer",
                                                "rejection": "rejected",
                                                "status_update": ai_result.status.value
                                                if ai_result.status
                                                else None,
                                            }
                                            new_status = intent_to_status.get(
                                                ai_result.intent
                                            )

                                            notes_parts = []
                                            if ai_result.interview_date:
                                                notes_parts.append(
                                                    f"Interview: {ai_result.interview_date}"
                                                )
                                            if ai_result.notes:
                                                notes_parts.append(ai_result.notes)
                                            notes = (
                                                " | ".join(notes_parts)
                                                if notes_parts
                                                else None
                                            )

                                            update_job_status(
                                                job,
                                                new_status=new_status,
                                                notes=notes,
                                                activity_type=ActivityType.EMAIL,
                                                prefix="Email AI: ",
                                            )
                                            self.stdout.write(
                                                f"  [AI] Updated {job.company} → {new_status}"
                                            )
                                        else:
                                            logger.warning(
                                                f"email.ai.no_matching_job company={ai_result.company}"
                                            )
                                    else:
                                        logger.warning("email.ai.no_user")
                                else:
                                    logger.debug(
                                        f"email.ai.skipped intent={ai_result.intent} confidence={ai_result.confidence}"
                                    )
                            else:
                                logger.debug(
                                    f"email.ai.low_confidence confidence={ai_result.confidence}"
                                )
                        except Exception as e:
                            logger.error(f"email.ai_failed: {e}")
                            pass

                    if not parsed.get("title"):
                        self.stdout.write(
                            f"  [SKIP] no title extracted from: {parsed.get('raw_subject', subject)}"
                        )
                        logger.warning(
                            "email.skipped reason=no_title subject=%s",
                            parsed.get("raw_subject", subject),
                        )
                        continue

                parsed["extra"] = {"raw_email_subject": parsed["raw_subject"]}
                user = _get_email_user()
                if not user:
                    logger.error("email.no_user_found")
                    continue
                job, created = upsert_job(
                    parsed,
                    user=user,
                    activity_type=ActivityType.EMAIL,
                    activity_prefix=f"Email: {parsed['raw_subject']} -- ",
                )
                self.stdout.write(
                    f"  [OK] {parsed['title']} @ {parsed['company']} [{parsed['status']}]"
                )
                logger.info(
                    "email.processed title=%s company=%s status=%s created=%s",
                    parsed["title"],
                    parsed["company"],
                    parsed["status"],
                    created,
                )

            mail.logout()
        except Exception as e:
            self.stderr.write(f"Error processing emails: {e}")
            logger.error("email.processing_error error=%s", e, exc_info=True)
            try:
                mail.logout()
            except:
                pass
            return

        self.stdout.write(self.style.SUCCESS("Email processing complete."))

    def _decode_header(self, value):
        if value is None:
            return ""
        decoded, encoding = decode_header(value)[0]
        if isinstance(decoded, bytes):
            return decoded.decode(encoding or "utf-8", errors="replace")
        return decoded
