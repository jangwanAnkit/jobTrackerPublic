import requests
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Register the Telegram webhook URL with the Telegram Bot API"

    def add_arguments(self, parser):
        parser.add_argument(
            "webhook_url",
            type=str,
            help="Public HTTPS URL for the webhook (e.g. https://yourdomain.com/api/telegram/webhook/)",
        )

    def handle(self, *args, **options):
        token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
        secret = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")

        if not token:
            self.stderr.write("TELEGRAM_BOT_TOKEN is not set in settings.")
            return

        webhook_url = options["webhook_url"]

        if not webhook_url.startswith("https://"):
            self.stderr.write("Webhook URL must use HTTPS.")
            return

        api_url = f"https://api.telegram.org/bot{token}/setWebhook"
        payload = {
            "url": webhook_url,
        }
        if secret:
            payload["secret_token"] = secret

        try:
            resp = requests.post(api_url, json=payload, timeout=10)
            result = resp.json()
        except requests.RequestException as e:
            self.stderr.write(f"Request failed: {e}")
            return

        if result.get("ok"):
            self.stdout.write(self.style.SUCCESS(f"Webhook registered: {webhook_url}"))
            self.stdout.write(f"  Description: {result.get('description', '')}")
        else:
            self.stderr.write(f"Failed: {result.get('description', 'Unknown error')}")

        # Also print current webhook info
        info_url = f"https://api.telegram.org/bot{token}/getWebhookInfo"
        try:
            info_resp = requests.get(info_url, timeout=10)
            info = info_resp.json().get("result", {})
            self.stdout.write(f"\n  Current webhook URL: {info.get('url', 'none')}")
            self.stdout.write(f"  Pending updates: {info.get('pending_update_count', 0)}")
            if info.get("last_error_message"):
                self.stdout.write(
                    self.style.WARNING(f"  Last error: {info['last_error_message']}")
                )
        except requests.RequestException:
            pass
