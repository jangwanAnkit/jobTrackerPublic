import requests
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Configure Telegram bot with BotFather (commands, description, etc.)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--name",
            type=str,
            help="Bot name (username without @)",
            default=None,
        )

    def handle(self, *args, **options):
        token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")

        if not token:
            self.stderr.write("TELEGRAM_BOT_TOKEN is not set in settings.")
            return

        bot_name = options.get("name")
        if not bot_name:
            # Try to get from config
            bot_name = getattr(settings, "TELEGRAM_BOT_NAME", None)

        base_url = f"https://api.telegram.org/bot{token}"

        # Step 1: Set bot description
        self.set_bot_description(base_url)

        # Step 2: Set bot short description
        self.set_bot_short_description(base_url)

        # Step 3: Set menu commands
        self.set_commands(base_url)

        # Step 4: Get bot info
        self.show_bot_info(base_url)

        self.stdout.write(self.style.SUCCESS("\nBot configuration complete!"))
        self.stdout.write("\nNext steps:")
        self.stdout.write("1. Run: python manage.py setup_telegram_webhook <your-url>")
        self.stdout.write("2. Open Telegram and message /start to your bot")

    def set_bot_description(self, base_url):
        """Set the long description shown in bot profile."""
        description = """🤖 Job Tracker Bot - Track your job applications via Telegram

Add jobs using:
• JSON: {"title": "SDE", "company": "Google"}
• /add command
• /email_txt for plain text emails
• Or just type naturally!

AI Features:
• Paste a job URL and it auto-fetches details
• "Show me my applications" - query your jobs
• "Just applied to X at Y" - natural language adding

Commands:
/start - Get started
/help - Show help
/list - List active jobs
/add - Add a new job
/ask - Query your jobs naturally (AI)
/email_txt - Parse email text
/email_html - Parse HTML email"""

        # Try both endpoint names (Bot API 6.8+ uses setBotDescription, older uses setMyDescription)
        for method in ["setBotDescription", "setMyDescription"]:
            try:
                resp = requests.post(
                    f"{base_url}/{method}",
                    json={"description": description},
                    timeout=10,
                )
                result = resp.json()
                if result.get("ok"):
                    self.stdout.write(
                        self.style.SUCCESS(f"✓ Bot description set (via {method})")
                    )
                    return
            except requests.RequestException:
                continue

        # If we get here, both methods failed - just log and continue
        self.stdout.write(
            self.style.WARNING(
                "⚠ Could not set description (requires group/channel bot)"
            )
        )
        self.stdout.write(
            "   Tip: Descriptions can only be set for bots in groups/channels via API"
        )
        self.stdout.write(
            "   You can set it manually via @BotFather → Bot Settings → Description"
        )

    def set_bot_short_description(self, base_url):
        """Set short description shown in bot preview."""
        short_desc = "Track job applications via Telegram. Add jobs with JSON, /add, or natural language."

        for method in ["setBotShortDescription", "setMyShortDescription"]:
            try:
                resp = requests.post(
                    f"{base_url}/{method}",
                    json={"short_description": short_desc},
                    timeout=10,
                )
                result = resp.json()
                if result.get("ok"):
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"✓ Bot short description set (via {method})"
                        )
                    )
                    return
            except requests.RequestException:
                continue

        self.stdout.write(
            self.style.WARNING(
                "⚠ Could not set short description (requires group/channel bot)"
            )
        )
        self.stdout.write(
            "   You can set it manually via @BotFather → Bot Settings → About"
        )

    def set_commands(self, base_url):
        """Register bot commands with Telegram."""
        commands = [
            {"command": "start", "description": "Get started with the bot"},
            {"command": "help", "description": "Show help and usage examples"},
            {"command": "list", "description": "List all active job applications"},
            {"command": "add", "description": "Add a new job application"},
            {"command": "email_txt", "description": "Parse plain text email"},
            {"command": "email_html", "description": "Parse HTML email"},
            {"command": "ask", "description": "Query your jobs naturally (AI)"},
        ]

        try:
            resp = requests.post(
                f"{base_url}/setMyCommands",
                json={"commands": commands},
                timeout=10,
            )
            result = resp.json()
            if result.get("ok"):
                self.stdout.write(self.style.SUCCESS(f"✓ Set {len(commands)} commands"))
                for cmd in commands:
                    self.stdout.write(f"   /{cmd['command']} - {cmd['description']}")
            else:
                self.stderr.write(
                    f"✗ Failed to set commands: {result.get('description')}"
                )
        except requests.RequestException as e:
            self.stderr.write(f"✗ Request failed: {e}")

    def show_bot_info(self, base_url):
        """Display current bot info."""
        try:
            resp = requests.get(f"{base_url}/getMe", timeout=10)
            result = resp.json()
            if result.get("ok"):
                bot = result.get("result", {})
                self.stdout.write(f"\n🤖 Bot Info:")
                self.stdout.write(f"   Name: {bot.get('first_name')}")
                self.stdout.write(f"   @username: @{bot.get('username')}")
                self.stdout.write(f"   Can join groups: {bot.get('can_join_groups')}")
                self.stdout.write(
                    f"   Can read all messages: {bot.get('can_read_all_group_messages')}"
                )
        except requests.RequestException as e:
            self.stderr.write(f"✗ Failed to get bot info: {e}")
