import cmd
import logging
from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.management.base import BaseCommand

from jobs.telegram_ai import _chat_history, _add_to_history
from jobs.telegram_parser import parse_telegram_message, HELP_TEXT
from jobs.telegram_views import _route_freeform_message
from jobs.services import upsert_job
from jobs.models import Activity, ActivityType

logger = logging.getLogger(__name__)
User = get_user_model()


def _get_telegram_user():
    """Resolve the Django user for bot interactions."""
    email = getattr(settings, "TELEGRAM_BOT_USER_EMAIL", None)
    if email:
        user = User.objects.filter(email=email).first()
        if user:
            return user
    return User.objects.order_by("id").first()


class BotCLI(cmd.Cmd):
    intro = "🤖 Job Tracker CLI (type /help for commands, Ctrl+C to exit)\n"
    prompt = "> "

    def __init__(self):
        super().__init__()
        self.user = _get_telegram_user()
        self.chat_id = "cli_session"
        if self.user:
            self.intro += f"Logged in as: {self.user.email}\n"
        else:
            self.intro += "⚠️ No user found!\n"

    def cmdloop(self, intro=None):
        """Custom cmdloop."""
        self.stdout.write(self.intro)
        while True:
            try:
                line = input(self.prompt)
                if not line:
                    continue
                if line.startswith("/"):
                    line_stripped = line[1:]
                    cmd, arg, line = self.parseline(line_stripped)
                    if cmd:
                        super().onecmd(line)
                    else:
                        self.msg(
                            f"Unknown command: /{line_stripped}. Type /help for available commands."
                        )
                elif line.lower() in ("exit", "quit"):
                    self.msg("Goodbye!")
                    break
                else:
                    self.default(line)
            except KeyboardInterrupt:
                self.msg("")
                self.msg("Goodbye!")
                break
            except EOFError:
                self.msg("")
                self.msg("Goodbye!")
                break

    def do_help(self, arg):
        """Show help - use /help for full help, or CLI-specific help"""
        if arg in ("add", "email_txt", "email_html"):
            self.msg(HELP_TEXT.replace("\\", ""))
            return

        self.msg("Available CLI commands:")
        self.msg("  /help      - Show this help")
        self.msg("  /start     - Get started")
        self.msg("  /list      - List active jobs")
        self.msg("  /add       - Add a job (key:value format)")
        self.msg("  /email_txt - Parse plain text email")
        self.msg("  /email_html - Parse HTML email")
        self.msg("  /whoami    - Show current user")
        self.msg("  /clear     - Clear chat context")
        self.msg("  /exit      - Exit the REPL")
        self.msg("")
        self.msg("Or just type naturally to use AI parsing!")

    def _show_help(self):
        """Show full help message from telegram_parser"""
        self.msg(HELP_TEXT.replace("\\", ""))

    def do_start(self, arg):
        """Get started - same as /help"""
        self._show_help()

    def do_list(self, arg):
        """List active jobs"""
        if not self.user:
            self.msg("⚠️ No user configured!")
            return
        
        jobs = self.user.jobs.exclude(status__in=["rejected", "ghosted", "archived"]).order_by("-updated_at")[:15]
        if not jobs:
            self.msg("📋 You have no active job applications.")
            return

        lines = ["📋 Active Applications:\n"]
        status_emoji_map = {"saved": "⭐", "applied": "📤", "assessment": "📝", "interview": "🗓️", "offer": "🎉"}
        for j in jobs:
            emoji = status_emoji_map.get(j.status, "•")
            lines.append(f"{emoji} {j.title} @ {j.company} [{j.status}] - {j.updated_at.strftime('%d %b')}")
        self.msg("\n".join(lines))

    def do_add(self, arg):
        """Add a job with key:value pairs"""
        if not self.user:
            self.msg("⚠️ No user configured!")
            return

        if not arg:
            self.msg(
                "Usage: /add\ntitle: Backend Engineer\ncompany: Stripe\nsource: linkedin\nstatus: applied"
            )
            return

        result = parse_telegram_message(f"/add\n{arg}")
        if result["mode"] == "error":
            self.msg(f"✗ {result['message']}")
            return

        job, created = upsert_job(
            result["data"],
            user=self.user,
            activity_type=ActivityType.TELEGRAM,
            activity_prefix="CLI: ",
        )
        if job:
            action = "Added" if created else "Updated"
            self.msg(
                f"✅ {action}: {job.title} @ {job.company}\nStatus: `{job.status}` | Source: `{job.source}`"
            )
        else:
            self.msg("⚠️ Could not add job. Title and company required.")

    def do_email_txt(self, arg):
        """Parse plain text email"""
        if not self.user:
            self.msg("⚠️ No user configured!")
            return

        if not arg:
            self.msg("Usage: /email_txt\nFrom: ...\nSubject: ...\nBody: ...")
            return

        result = parse_telegram_message(f"/email_txt\n{arg}")
        if result["mode"] == "error":
            self.msg(f"✗ {result['message']}")
            return

        job, created = upsert_job(
            result["data"],
            user=self.user,
            activity_type=ActivityType.EMAIL,
            activity_prefix="CLI email: ",
        )
        if job:
            action = "Added" if created else "Updated"
            self.msg(
                f"✅ {action}: {job.title} @ {job.company}\nStatus: `{job.status}` | Source: `{job.source}`"
            )
        else:
            self.msg("⚠️ Could not parse email. Title and company required.")

    def do_email_html(self, arg):
        """Parse HTML email"""
        if not self.user:
            self.msg("⚠️ No user configured!")
            return

        if not arg:
            self.msg("Usage: /email_html\n<html>...</html>")
            return

        result = parse_telegram_message(f"/email_html\n{arg}")
        if result["mode"] == "error":
            self.msg(f"✗ {result['message']}")
            return

        job, created = upsert_job(
            result["data"],
            user=self.user,
            activity_type=ActivityType.EMAIL,
            activity_prefix="CLI email: ",
        )
        if job:
            action = "Added" if created else "Updated"
            self.msg(
                f"✅ {action}: {job.title} @ {job.company}\nStatus: `{job.status}` | Source: `{job.source}`"
            )
        else:
            self.msg("⚠️ Could not parse HTML email. Title and company required.")

    def do_whoami(self, arg):
        """Show current user"""
        if self.user:
            self.msg(f"Logged in as: {self.user.email}")
        else:
            self.msg("No user found!")

    def do_clear(self, arg):
        """Clear chat context"""
        if self.chat_id in _chat_history:
            del _chat_history[self.chat_id]
        self.msg("Chat context cleared.")

    def do_exit(self, arg):
        """Exit the REPL"""
        self.msg("Goodbye!")
        return True

    def do_quit(self, arg):
        """Exit the REPL"""
        return True

    def default(self, line):
        """Process freeform messages"""
        if line.startswith("/"):
            line = line[1:]
            cmd, arg, line = self.parseline(line)
            if cmd:
                return super().onecmd(line)
            return self.msg(
                f"Unknown command: /{line}. Type /help for available commands."
            )

        if not self.user:
            self.msg("⚠️ No user configured!")
            return

        _add_to_history(self.chat_id, "user", line)

        try:
            reply = _route_freeform_message(line, self.user, self.chat_id)
            self.msg(reply)
        except Exception as e:
            logger.error("cli.error error=%s", e)
            self.msg(f"⚠️ Error: {e}")

    def msg(self, text):
        """Print a message"""
        print(text)


class Command(BaseCommand):
    help = "Start an interactive CLI REPL for testing the bot"

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("Starting Job Tracker CLI..."))
        cli = BotCLI()
        cli.cmdloop()
