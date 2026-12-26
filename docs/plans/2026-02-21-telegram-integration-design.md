# Telegram Bot Integration — Design Doc

## Overview

Add a Telegram Bot as the 2nd job ingestion source for JobTracker. The bot receives messages via **webhook** at a Django endpoint, parses them into job data, upserts into the database, and sends a confirmation reply.

## Architecture

```
Telegram Bot API ──POST──→ /api/telegram/webhook/ ──→ telegram_parser.py
                              │                              │
                    validate secret_token           parse message (4 modes)
                    validate chat_id                         │
                              │                              ▼
                              │                       services.py
                              │                     upsert_job()
                              │                              │
                              ▼                              ▼
                    POST sendMessage ◀──────── Job created/updated
                    (confirmation reply)           + Activity logged
```

## Input Formats

| Input | Trigger | Example |
|-------|---------|---------|
| **JSON** | Auto-detected `{...}` | `{"title": "SDE", "company": "Google", "source": "linkedin", "status": "applied"}` |
| **Key:Value** | `/add` command | `/add` followed by `title: SDE` / `company: Google` / etc. |
| **Plain text email** | `/email_txt` command | `/email_txt` followed by pasted email text |
| **HTML email** | `/email_html` command | `/email_html` followed by pasted email HTML |
| **Help** | `/help` | Shows usage examples |

### JSON/Key:Value Fields

| Field | Required | Default |
|-------|----------|---------|
| `title` | ✓ | — |
| `company` | ✓ | — |
| `source` | | `"telegram"` |
| `url` | | `""` |
| `status` | | `"saved"` |
| `location` | | `""` |
| `salary` | | `""` |
| `notes` | | `""` |
| `priority` | | `3` |

### Email Commands

`/email_txt` and `/email_html` parse the pasted content using the existing `parse_job_email()` pipeline — same regex patterns, source detection, and status detection.

## Security

1. **Secret token header** — Telegram sends `X-Telegram-Bot-Api-Secret-Token` on every webhook POST. Django rejects requests without the correct token.
2. **Chat ID check** — Only processes messages from the configured `TELEGRAM_CHAT_ID`. All others are silently ignored.
3. **CSRF exempt** — Webhook endpoint must be `@csrf_exempt` since Telegram can't send CSRF tokens.

## Confirmation Replies

Bot always replies via Telegram `sendMessage` API:

- **Success:** `✓ Added: Backend Engineer @ Stripe [applied] (linkedin)`
- **Updated:** `↻ Updated: SDE @ Google — status: applied → interview`
- **Error:** `✗ Error: "title" and "company" are required`
- **Help:** formatted usage examples

## Components

### `jobs/services.py` — Shared upsert logic

Extracted from `process_emails.py._upsert_job()`. Both email and Telegram commands call this.

```python
def upsert_job(parsed_data, activity_type, activity_description):
    """Returns (job, created: bool)"""
```

### `jobs/telegram_parser.py` — Message parsing

```python
def parse_telegram_message(text):
    """Returns {"mode": "json"|"add"|"email_txt"|"email_html"|"help"|"error", "data": {...}}"""
```

### `jobs/telegram_views.py` — Webhook endpoint

- `POST /api/telegram/webhook/` — receives Telegram updates
- Validates security, delegates to parser + services, sends reply

### `jobs/management/commands/setup_telegram_webhook.py`

One-time command to register the webhook URL with Telegram:
```bash
uv run python manage.py setup_telegram_webhook https://yourdomain.com/api/telegram/webhook/
```

## Config

```env
TELEGRAM_BOT_TOKEN=<from @BotFather>
TELEGRAM_CHAT_ID=<your chat ID>
TELEGRAM_WEBHOOK_SECRET=<random string for X-Telegram-Bot-Api-Secret-Token>
```
