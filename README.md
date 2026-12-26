# Job Tracker CRM

A Django-based job application tracking CRM with email parsing, Telegram bot ingestion, Kanban views, and analytics.

## Features

- Track job applications through stages (Saved, Applied, Assessment, Interview, Offer, Rejected, Ghosted, Archived)
- Kanban board and list views
- **Command palette** — quick-add jobs and navigate from keyboard
- Email parsing from Gmail IMAP with AI fallback
- **Telegram bot** — add jobs via JSON, key:value, or forwarded email text/HTML
- **AI-native layer** — multi-provider LLM support (OpenAI, Cerebras, NVIDIA, OpenRouter, Gemini)
- **AI command API** — parse and execute natural language commands via REST API
- **Idempotent Telegram processing** — Redis-based deduplication with DB fallback prevents duplicate jobs on webhook retries
- Activity logging with typed entries (status change, note, email, telegram, reminder)
- Analytics dashboard
- Contact management — link people to jobs
- Tag system — organize jobs with flexible tags
- **Cloudflare Access JWT authentication** (production) / auto-login (dev)
- REST API with DRF (CRUD for jobs, activities, tags, sources)

## Requirements

- Python 3.12+
- PostgreSQL 14+
- Redis 7+ (required for Telegram idempotency)
- Docker + Docker Compose (recommended for production)

---

## Deployment (Docker Compose - Recommended for VPS)

This is the **recommended production deployment method** using Docker Compose. The app shares a reverse proxy (Nginx) with other services via the `message-scheduler` Docker Compose project.

### Prerequisites

- VPS with Ubuntu 22.04+ (or any Linux with Docker)
- Docker and Docker Compose installed
- Domain name pointing to your VPS
- Cloudflare Access configured (optional but recommended)

### 1. Server Setup

```bash
# SSH into your VPS
ssh user@your-server-ip

# Install Docker
sudo apt update
sudo apt install -y docker.io docker-compose-plugin

# Add your user to docker group (logout and login again after)
sudo usermod -aG docker $USER

# Verify Docker installation
docker --version
docker compose version
```

### 2. Clone Repository

```bash
git clone <repo-url>
cd jobTracker
```

### 3. Environment Configuration

Copy the example environment file and configure:

```bash
cp .env.example .env
nano .env
```

Required production configuration:

```env
# Django
DEBUG=False
SECRET_KEY=your-very-secure-secret-key-here
ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com

# Database (PostgreSQL)
DB_NAME=test-secret
DB_USER=test-secret
DB_PASSWORD=your-secure-db-password
DB_HOST=db
DB_PORT=5432

# Redis (required for Telegram idempotency)
REDIS_URL=redis://redis:6379/0

# Email (Gmail IMAP)
EMAIL_HOST=imap.gmail.com
EMAIL_PORT=993
EMAIL_HOST_USER=test@example.com
EMAIL_HOST_PASSWORD=your-app-password

# Telegram Bot
TELEGRAM_BOT_TOKEN=your-bot-token
TELEGRAM_CHAT_ID=your-chat-id
TELEGRAM_WEBHOOK_SECRET=correct-secret

# AI (Optional - enables AI parsing)
AI_ENABLED=true
AI_PROVIDER=openai
AI_API_KEY=sk-...
AI_MODEL=gpt-4o-mini
AI_TIMEOUT=30
AI_FALLBACK_MODEL=
EMAIL_AI_CONFIDENCE_THRESHOLD=0.6

# Cloudflare Access (Production auth)
CF_TEAM_DOMAIN=https://yourdomain.cloudflareaccess.com
CF_AUDIENCE=your-cloudflare-audience-tag
```

### 4. Start Services

```bash
# Build and start all services
docker compose up -d --build

# Verify services are running
docker compose ps

# Check logs
docker compose logs -f web
docker compose logs -f redis
docker compose logs -f db
```

### 5. Database Setup

The `entrypoint.sh` script runs `collectstatic` and `migrate` automatically on container start, but you can also run them manually:

```bash
# Run migrations manually (if needed)
docker compose exec web python manage.py migrate

# Create superuser
docker compose exec web python manage.py createsuperuser

# Seed default job sources (optional)
docker compose exec web python manage.py seed_sources
```

### 6. Telegram Bot Setup

```bash
# Configure bot commands
docker compose exec web python manage.py setup_telegram_bot

# Register webhook (replace with your domain)
docker compose exec web python manage.py setup_telegram_webhook https://yourdomain.com/api/telegram/webhook/
```

### 7. Nginx Setup (Production)

The app uses a **shared Nginx** from the `message-scheduler` Docker Compose project. The jobtracker web container joins the same Docker network. The Nginx config is at `/home/user/message-scheduler/nginx/nginx.conf` and proxies `job.example.com` to `jobtracker-web-1:8000`.

Static files are served by Nginx from a shared Docker volume (`message-scheduler_static_volume`). The web container's `entrypoint.sh` runs `collectstatic` on every start to populate this volume with hashed+compressed files.

**Key**: Django 6.0 uses the `STORAGES` dict (not deprecated `STATICFILES_STORAGE`). The `CompressedManifestStaticFilesStorage` backend adds content hashes to filenames (e.g., `style.b2ed377733d0.css`), which busts Cloudflare's cache on every deploy.

**After deploying**, purge Cloudflare cache for `/static/*` to ensure new CSS/JS is served.

### 8. SSL Certificate (Let's Encrypt)

SSL is handled by the shared Nginx + Cloudflare. Let's Encrypt certs are managed in the `message-scheduler` project.

### 9. Cron Jobs

Set up cron for ghost detection and cleanup:

```bash
# Create log directory
mkdir -p /home/user/jobTracker/logs

# Edit crontab
crontab -e
```

Add these entries:
```bash
# Ghost detection (daily at midnight)
0 0 * * * cd /home/user/jobTracker && /usr/bin/docker compose exec -T web python manage.py detect_ghosts --apply >> /home/user/jobTracker/logs/ghost_detect.log 2>&1

# Cleanup processed Telegram updates (every 6 hours)
0 */6 * * * cd /home/user/jobTracker && /usr/bin/docker compose exec -T web python manage.py cleanup_processed_updates >> /home/user/jobTracker/logs/cleanup.log 2>&1
```

### 10. Maintenance Commands

```bash
# View logs
docker compose logs -f web

# Restart services
docker compose restart web

# Update deployment (pull latest code and rebuild)
git pull
docker compose up -d --build

# Run database migrations manually
docker compose exec web python manage.py migrate

# Re-collect static files manually
docker compose exec web python manage.py collectstatic --noinput

# Backup database
docker compose exec db pg_dump -U ${DB_USER} ${DB_NAME} > backup_$(date +%Y%m%d).sql

# Restore database
docker compose exec -T db psql -U ${DB_USER} ${DB_NAME} < backup_file.sql

# Access Django shell
docker compose exec web python manage.py shell

# Run tests
docker compose exec web python -m pytest tests/ -v

# Purge Cloudflare cache after deploy (if needed)
# Go to Cloudflare Dashboard > Caching > Purge Everything
```

---

## Local Development Setup

### 1. Clone and Setup Virtual Environment

```bash
git clone <repo-url>
cd jobTracker

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or: venv\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt
# or: uv pip install -r requirements.txt
```

### 2. PostgreSQL Setup

```bash
# Install PostgreSQL (Ubuntu)
sudo apt update
sudo apt install postgresql postgresql-contrib

# Create database and user
sudo -u postgres psql

CREATE DATABASE test-secret;
CREATE USER test-secret WITH PASSWORD 'test-secret';
GRANT ALL PRIVILEGES ON DATABASE test-secret TO test-secret;
```

### 3. Environment Variables

Copy `.env.example` to `.env` and configure:

```bash
cp .env.example .env
```

Edit `.env`:
```env
DEBUG=True
SECRET_KEY=your-secret-key
DB_NAME=test-secret
DB_USER=test-secret
DB_PASSWORD=test-secret
DB_HOST=localhost
DB_PORT=5432
ALLOWED_HOSTS=localhost,127.0.0.1

# Redis (required even for local dev now)
REDIS_URL=redis://localhost:6379/0

# Email (Gmail IMAP)
EMAIL_HOST=imap.gmail.com
EMAIL_PORT=993
EMAIL_HOST_USER=test@example.com
EMAIL_HOST_PASSWORD=test-secret

# Telegram Bot
TELEGRAM_BOT_TOKEN=your-bot-token
TELEGRAM_CHAT_ID=your-chat-id
TELEGRAM_WEBHOOK_SECRET=correct-secret
```

**Note:** For Gmail, use an [App Password](https://support.google.com/accounts/answer/185833).

### 4. Run Migrations

```bash
python manage.py migrate
```

### 5. Create Superuser

```bash
python manage.py createsuperuser
```

### 6. Seed Job Sources (Optional)

```bash
python manage.py seed_sources
```

### 7. Run Development Server

```bash
python manage.py runserver
```

Visit http://localhost:8000

---

## Docker Compose Architecture

The Docker Compose setup includes:

- **web**: Django application (gunicorn with 6 workers, 2 threads, 120s timeout)
- **db**: PostgreSQL 16 database
- **redis**: Redis 7 (for Telegram idempotency and LLM result caching)

The app shares a reverse proxy (Nginx) with other services via the `message-scheduler` Docker Compose project. The web container joins the same Docker network as the shared Nginx.

### Service Dependencies

```
web depends on: db, redis
nginx (external) depends on: web (same Docker network)
```

### Volume Mounts

- `pgdata`: Persistent PostgreSQL data
- `redis_data`: Persistent Redis data
- `message-scheduler_static_volume`: Shared static files (external volume, also mounted by Nginx)
- `.:/app`: Source code bind mount from host

---

## Telegram Bot Setup

### 1. Create Bot

1. Open Telegram and message [@BotFather](https://t.me/BotFather)
2. Send `/newbot` and follow the prompts
3. Copy the bot token → set `TELEGRAM_BOT_TOKEN` in `.env`

### 2. Get Your Chat ID

1. Message your new bot with any text
2. Visit `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates`
3. Find `"chat":{"id": 123456789}` → set `TELEGRAM_CHAT_ID` in `.env`

### 3. Set Webhook Secret

Generate a random string and set `TELEGRAM_WEBHOOK_SECRET` in `.env`:
```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 4. Configure Bot (Commands & Description)

```bash
python manage.py setup_telegram_bot
```

This sets:
- Bot menu commands (`/start`, `/help`, `/list`, `/add`, `/email_txt`, `/email_html`, `/ask`)
- Bot description (if bot is added to a group/channel)

Note: Description/About may need manual setting via BotFather if bot is not in a group.

### 5. Register Webhook

```bash
# Local development with ngrok
python manage.py setup_telegram_webhook https://your-ngrok-url.ngrok.io/api/telegram/webhook/

# Production
python manage.py setup_telegram_webhook https://yourdomain.com/api/telegram/webhook/
```

### 6. Usage

Send messages to your bot in any of these formats:

**JSON:**
```json
{"title": "SDE", "company": "Google", "source": "linkedin", "status": "applied"}
```

**/add command:**
```
/add
title: Backend Engineer
company: Stripe
source: linkedin
status: applied
```

**/email_txt — paste email text:**
```
/email_txt
From: no-reply@wellfound.com
Subject: Your application to SDE at Google
Body: You applied to SDE at Google.
```

**/email_html — paste email HTML:**
```
/email_html
<html>...email HTML...</html>
```

**/list — list active jobs:**
```
/list
```

**/ask — query your jobs (AI):**
```
/ask Show me all companies with interview status
```

Only `title` and `company` are required. All other fields have defaults.

### AI-Powered Features (Optional)

Enable AI for natural language processing in Telegram and smarter email parsing:

```env
AI_ENABLED=true
AI_PROVIDER=openai           # openai, cerebras, nvidia, openrouter, gemini
AI_API_KEY=sk-...
AI_MODEL=gpt-4o-mini
AI_TIMEOUT=30                # LLM request timeout in seconds (default: 30)
AI_FALLBACK_MODEL=            # Optional fallback model if primary fails
EMAIL_AI_CONFIDENCE_THRESHOLD=0.6
```

**Provider-specific notes:**
- **OpenAI**: Uses `Mode.TOOLS` (tool calling) — works with gpt-4o-mini, gpt-4o, etc.
- **Cerebras**: Uses `Mode.MD_JSON` (JSON in markdown) — works with llama3.1-8b, qwen-3-235b-a22b-instruct-2507
- **NVIDIA/OpenRouter**: Uses `Mode.MD_JSON` by default
- **Gemini**: Uses `Mode.JSON_SCHEMA`
- Cerebras has rate limits (429 errors) — the 30s timeout with proper error handling prevents Gunicorn worker hangs

**Telegram AI features:**
- Natural language: "Just applied to SRE at Google" → auto-creates job
- Add notes: "Add note on Google SRE: had phone screen today" → adds note to existing job
- Status updates: "They ghosted me" → updates status
- Job URLs: Paste a job posting URL → auto-fetches details
- Queries: "Show me all interview stage applications"
- List jobs: "Show all my applications"
- Conversation context: Remembers last 5 messages per chat

**Email AI features:**
- Auto-parses emails when regex fails
- Detects intent: new_application, interview_invite, offer, rejection
- Fuzzy-matches company names to existing jobs (uses rapidfuzz)
- Skips low-confidence/unrelated emails
- Centralized status updates with proper `applied_at` handling

---

## Email Forwarding Setup

### Gmail Filter → `jobs@domain`

1. **Purchase domain** (e.g., `yourdomain.com`)

2. **Create catch-all email** in your domain registrar:
   - Set up email forwarding: `*@yourdomain.com` → `test@example.com`

3. **In Gmail, create filter:**
   - To: `jobs@yourdomain.com`
   - Action: Apply label "Job Emails" (optional)

### Mailbox Configuration for IMAP

The email processor uses Gmail IMAP. Ensure:

1. IMAP is enabled in Gmail settings
2. Use [App Password](https://support.google.com/accounts/answer/185833) (not your regular password)
3. The account has access to IMAP

Environment variables:
```env
EMAIL_HOST=imap.gmail.com
EMAIL_PORT=993
EMAIL_HOST_USER=test@example.com
EMAIL_HOST_PASSWORD=xxxx xxxx xxxx xxxx
```

---

## Project Structure

```
jobTracker/
├── config/                  # Django config (settings, urls, wsgi, asgi)
├── jobs/                    # Main application
│   ├── models.py            # Job, Activity, Contact, Tag, Source, ProcessedUpdate models
│   ├── views.py             # HTMX views (kanban, list, analytics, CRUD)
│   ├── views_api.py          # AI command API endpoints (parse + execute)
│   ├── api_views.py          # DRF ViewSets (Job, Activity, Tag, Source)
│   ├── serializers.py        # DRF serializers (read/write variants)
│   ├── forms.py              # Django ModelForm for Job
│   ├── admin.py              # Django admin config
│   ├── urls.py               # HTMX URL routing
│   ├── api_urls.py            # DRF API router URLs
│   ├── services.py            # Shared helpers (upsert_job, find_job_fuzzy, add_note_to_job, update_job_status)
│   ├── ai_service.py          # Shared AI service layer (command parsing, intent classification)
│   ├── ai_schemas.py          # Pydantic schemas (IntentClassification, NotePayload, JobUpdatePayload)
│   ├── llm_client.py          # Multi-provider LLM client (instructor, per-provider mode, configurable timeout)
│   ├── telegram_ai.py         # 3-stage AI pipeline with confidence gating
│   ├── telegram_parser.py     # Telegram message parsing (JSON, key:value, email)
│   ├── telegram_views.py      # Telegram webhook endpoint + freeform routing
│   ├── telegram_query.py      # NLP query handler for read-only queries
│   ├── email_ai.py            # AI email classifier with fuzzy matching
│   ├── email_parser.py         # Email parsing from IMAP
│   ├── idempotency.py          # Redis-based deduplication + DB fallback for Telegram
│   ├── middleware.py           # CloudflareAuthMiddleware + RequestLoggingMiddleware
│   ├── cloudflare_auth.py     # JWT verification for Cloudflare Access
│   ├── apps.py                 # Django app config
│   └── management/commands/
│       ├── seed_sources.py               # Seed default job sources
│       ├── process_emails.py             # Process email inbox via IMAP
│       ├── setup_telegram_bot.py         # Configure bot commands
│       ├── setup_telegram_webhook.py     # Register webhook URL
│       ├── bot_cli.py                    # Interactive CLI for testing bot locally
│       ├── detect_ghosts.py              # Auto-mark jobs as ghosted after 14 days
│       ├── import_email.py               # Import email files to test parsing
│       ├── normalize_sources.py          # Merge case-duplicate sources
│       ├── populate_test_data.py         # Generate test data
│       └── cleanup_processed_updates.py  # Cleanup old ProcessedUpdate records
├── templates/
│   ├── base.html, kanban.html, job_list.html, job_detail.html
│   ├── job_create.html, job_edit.html, job_form.html
│   ├── analytics/dashboard.html
│   ├── jobs/components/command-palette.html
│   ├── jobs/partials/activity_list.html, job_table.html, kanban_card.html
│   └── account/login.html, socialaccount/signup.html
├── static/
│   ├── css/style.css
│   ├── js/command-palette.js
│   └── favicon.ico, favicon.svg, icon-192.png, icon-512.png, apple-touch-icon.png, site.webmanifest
├── tests/                    # Test suite
│   ├── test_ai_parsing.py
│   ├── test_ai_service.py
│   ├── test_api.py
│   ├── test_cloudflare_auth.py
│   ├── test_email_parser.py
│   ├── test_models.py
│   ├── test_telegram.py
│   ├── test_views.py
│   └── test_views_api.py
├── nginx/nginx.conf           # Nginx reverse proxy config
├── scripts/                   # Utilities (crontab setup)
├── Dockerfile                 # Docker container build
├── docker-compose.yml         # Docker Compose for production deployment
├── pyproject.toml             # Python project config (uv)
├── .env.example               # Environment template
├── AGENTS.md                  # Context for AI agents
└── manage.py
```

---

## Authentication

### Production (Cloudflare Access)
The app is deployed behind Cloudflare Zero Trust. Authentication is handled at the edge via Cloudflare Access JWT.

**Environment variables:**
```env
CF_TEAM_DOMAIN=https://your-team.cloudflareaccess.com
CF_AUDIENCE=your-cloudflare-audience-tag
```

The middleware (`jobs/middleware.py:CloudflareAuthMiddleware`) reads the `Cf-Access-Jwt-Assertion` header, verifies the JWT cryptographically, and resolves/creates the Django User by email.

### Local Development
When `DEBUG=True`, the middleware auto-authenticates as the first user in the database. No Cloudflare JWT or OAuth required.

### Allauth (Dormant)
django-allauth is installed but bypassed. Kept for potential future use. Templates at `templates/account/login.html`.

---

## Commands

```bash
# Development
python manage.py runserver                    # Dev server
python manage.py check                        # Verify config
python manage.py migrate                      # Run migrations
python manage.py shell                        # Django shell

# Telegram
python manage.py setup_telegram_webhook <url> # Register Telegram webhook
python manage.py setup_telegram_bot           # Configure bot commands

# Data management
python manage.py seed_sources                 # Seed default job sources
python manage.py normalize_sources [--dry-run] # Merge case-duplicate sources
python manage.py populate_test_data [--jobs N] # Generate test data (default: 20 jobs)
python manage.py bot_cli                      # Interactive CLI for testing bot locally

# Email processing
python manage.py process_emails               # Process email inbox
python manage.py import_email <files...>       # Import email files for parsing test

# Ghost detection
python manage.py detect_ghosts                # Ghost detection (dry-run)
python manage.py detect_ghosts --apply        # Ghost detection (apply changes)
python manage.py detect_ghosts --days 21      # Custom threshold

# Maintenance
python manage.py cleanup_processed_updates               # Cleanup old Telegram updates (default 24h)
python manage.py cleanup_processed_updates --max-age-hours 48 --dry-run  # Preview cleanup
python manage.py collectstatic                # Collect static files

# Testing
python -m pytest tests/ -v                    # Run all tests
python -m pytest tests/test_ai_parsing.py -v    # Run AI parsing tests
python -m pytest tests/test_ai_service.py -v     # Run AI service tests
python -m pytest tests/test_telegram.py -v       # Run Telegram tests
python -m pytest tests/test_views_api.py -v      # Run AI command API tests
```

### Docker Compose Commands

```bash
# Start services
docker compose up -d

# View logs
docker compose logs -f web
docker compose logs -f redis
docker compose logs -f db

# Run management commands
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_sources
docker compose exec web python -m pytest tests/ -v

# Restart services
docker compose restart web

# Update after code changes (rebuild + restart)
git pull
docker compose up -d --build

# Backup database
docker compose exec db pg_dump -U ${DB_USER} ${DB_NAME} > backup_$(date +%Y%m%d).sql
```

---

## Testing

```bash
# Run specific test files
python -m pytest tests/test_cloudflare_auth.py -v
python -m pytest tests/test_ai_parsing.py -v
python -m pytest tests/test_ai_service.py -v
python -m pytest tests/test_api.py -v
python -m pytest tests/test_email_parser.py -v
python -m pytest tests/test_telegram.py -v
python -m pytest tests/test_views.py -v
python -m pytest tests/test_views_api.py -v

# Run all tests
python -m pytest tests/ -v
```

---

## Security

### Telegram Bot
- **Chat ID verification**: Only messages from `TELEGRAM_CHAT_ID` are accepted
- **Secret token**: Webhook validates `X-Telegram-Bot-Api-Secret-Token` header
- **Idempotency**: Redis-based deduplication prevents duplicate processing on webhook retries
- **DB Fallback**: If Redis is down, uses `ProcessedUpdate` database model as fallback
- Unknown chat IDs are logged and silently rejected (returns 200 to prevent retries)

### Cloudflare Access (Production)
- JWT tokens verified against Cloudflare's public keys
- User resolved/created by email from JWT claims
- Local development (`DEBUG=True`) bypasses auth

### AI Features
- AI parsing is optional (`AI_ENABLED=false` by default)
- Low-confidence emails are skipped automatically
- All AI actions create Activity records for audit trail
- LLM results are cached in Redis to prevent duplicate API calls on retries
- Rate-limited/timeout LLM calls return user-friendly errors instead of hanging
- Per-provider instructor modes: `TOOLS` (OpenAI), `MD_JSON` (Cerebras, NVIDIA), `JSON_SCHEMA` (Gemini)
- Configurable timeout (`AI_TIMEOUT`, default 30s) prevents Gunicorn worker exhaustion

---

## Troubleshooting

### Telegram duplicate messages
If you're seeing duplicate job entries when Telegram retries webhooks:

1. Verify Redis is running: `docker compose ps redis`
2. Check Redis connection in logs: `docker compose logs web | grep -i redis`
3. Verify `REDIS_URL` is set in `.env`
4. Check that the `ProcessedUpdate` table exists: `docker compose exec web python manage.py dbshell` → `\dt`

### Redis connection issues
```bash
# Test Redis connection
docker compose exec web python -c "import redis; r = redis.from_url('redis://redis:6379/0'); print(r.ping())"

# View Redis logs
docker compose logs redis
```

### Database migrations
```bash
# Check migration status
docker compose exec web python manage.py showmigrations

# Run specific migration
docker compose exec web python manage.py migrate jobs 0006
```

### Clear Redis cache
```bash
docker compose exec redis redis-cli FLUSHDB
```

---

## License

MIT
