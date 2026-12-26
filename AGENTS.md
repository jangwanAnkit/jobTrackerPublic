# AGENTS.md — Context for AI Agents

This file provides essential context for AI agents working on this codebase.

## Project Overview

**Job Tracker CRM** — Django 6.0 + Python 3.12 job application tracking system with:
- Kanban board + list views + command palette
- REST API (Django REST Framework) with AI command endpoints
- Email parsing (Gmail IMAP) with AI fallback
- Telegram bot with AI-powered freeform parsing
- **Idempotent Telegram processing** — Redis-based deduplication with DB fallback prevents duplicate jobs on webhook retries
- AI-native layer: multi-provider LLM support (OpenAI, Cerebras, NVIDIA, OpenRouter, Gemini)
- Contact management and tag system
- Analytics dashboard
- Cloudflare Access JWT authentication (primary)
- django-allauth (dormant fallback)

## Architecture Overview

### Deployment Architecture

The application runs on a VPS alongside other services (message-scheduler, Gitea, etc.), all sharing a single Nginx container from the `message-scheduler` Docker Compose project. The jobtracker web container joins the same Docker network as the shared Nginx.

```
┌──────────────────────────────────────────────────┐
│  Cloudflare Access (Zero Trust)                   │
│  → JWT auth at edge, proxies to Nginx             │
└──────────────────┬───────────────────────────────┘
                   │
┌──────────────────▼───────────────────────────────┐
│  Shared Nginx (message-scheduler project)         │
│  - Serves /static/ from shared volume             │
│  - Proxies / to jobtracker-web-1:8000             │
│  - Also proxies other services (Gitea, bot, etc.) │
└──────────────────┬───────────────────────────────┘
                   │
┌──────────────────▼───────────────────────────────┐
│  JobTracker Web Container                         │
│  - Django + Gunicorn (6 workers, 2 threads)       │
│  - Whitenoise serves static files (with manifest) │
│  - Entrypoint runs collectstatic + migrate         │
└──────────┬───────────────────────────────────────┘
           │
       ┌───┴───┐
       │       │
    ┌──▼──┐ ┌──▼──┐
    │  DB │ │Redis│ ← PostgreSQL 16 + Redis 7
    └─────┘ └─────┘
```

**Key deployment details:**
- Static files are served by Nginx from a shared Docker volume (`message-scheduler_static_volume`) mounted at `/app/staticfiles` in both Nginx and the web container
- The web container's `entrypoint.sh` runs `collectstatic` on every start to populate the shared volume with hashed+compressed static files
- Django's `STORAGES` setting uses `CompressedManifestStaticFilesStorage` which adds content hashes to filenames (e.g., `style.b2ed377733d0.css`) — this busts Cloudflare's cache on every deploy
- The Nginx config is in the `message-scheduler` project at `/home/user/message-scheduler/nginx/nginx.conf`, NOT in this repo
- Cloudflare caches aggressively; after deploys, purge the Cloudflare cache for `/static/*`

### Idempotency System (Critical for Telegram)

**Problem**: Telegram webhook retries (60s timeout) + multiple gunicorn workers = duplicate job creation and duplicate LLM calls.

**Solution**: Three-tier deduplication in `jobs/idempotency.py`:

1. **Redis (Primary)** — Fast SET NX with 1-hour TTL for update_id deduplication
2. **Database (Fallback)** — `ProcessedUpdate` model stores processed update_ids for durability
3. **Graceful Degradation** — If both Redis and DB fail, returns `False` (allows processing)

**LLM Result Caching** — Redis-based cache (30-min TTL) prevents duplicate API calls:
- `get_cached_llm_result(update_id)` — Check cache before AI pipeline
- `cache_llm_result(update_id, result)` — Store result after processing

**Reply Deduplication** — Prevents duplicate Telegram messages to user:
- `is_reply_sent(update_id)` — Check if reply already sent
- `mark_reply_sent(update_id)` — Mark reply as sent

## Key Files

| File | Purpose |
|------|---------|
| `config/settings.py` | Django settings (includes CF_TEAM_DOMAIN, AI_* settings, AI_TIMEOUT, AI_FALLBACK_MODEL, REDIS_URL, STORAGES with CompressedManifestStaticFilesStorage) |
| `config/urls.py` | URL routing (includes allauth.urls) |
| `docker-compose.yml` | Production Docker Compose configuration (web, db, redis) — uses shared `message-scheduler_static_volume` for static files |
| `jobs/models.py` | Models: Job, Activity, Contact, Tag, Source, **ProcessedUpdate** |
| `jobs/views.py` | HTMX views (kanban, list, analytics, CRUD) — all have `@login_required` |
| `jobs/views_api.py` | AI command API endpoints: `ai_command` (parse), `ai_execute` (execute) — `IsAuthenticated`, timeout/rate-limit error responses (504/503) |
| `jobs/api_views.py` | DRF ViewSets (Job, Activity, Tag, Source) — `IsAuthenticated` |
| `jobs/serializers.py` | DRF serializers: Source, Tag, Activity, Job (read/write), Contact |
| `jobs/forms.py` | Django ModelForm for Job |
| `jobs/admin.py` | Django admin config for Job, Activity, Contact, Tag, Source, ProcessedUpdate |
| `jobs/urls.py` | HTMX URL routing |
| `jobs/api_urls.py` | DRF API router URLs |
| `jobs/middleware.py` | CloudflareAuthMiddleware + RequestLoggingMiddleware |
| `jobs/cloudflare_auth.py` | JWT verification for Cloudflare Access |
| `jobs/llm_client.py` | Multi-provider LLM client factory (instructor, 30s timeout) |
| `jobs/ai_service.py` | Shared AI service layer: parse_command, intent classification, job matching, timeout/rate-limit handling |
| `jobs/ai_schemas.py` | Pydantic schemas: IntentClassification, NotePayload, JobUpdatePayload, TelegramParseResult |
| `jobs/telegram_ai.py` | 3-stage AI pipeline with confidence gating and conversation context |
| `jobs/telegram_parser.py` | Telegram message parsing (JSON, key:value, email text/HTML) |
| `jobs/telegram_views.py` | Telegram webhook endpoint + freeform routing (uses idempotency layer) |
| `jobs/telegram_query.py` | NLP query handler for read-only queries |
| `jobs/email_ai.py` | AI email classifier with fuzzy matching |
| `jobs/email_parser.py` | Email parsing from IMAP |
| `jobs/idempotency.py` | **NEW** Redis-based deduplication + DB fallback + LLM result cache |
| `jobs/services.py` | Shared helpers: upsert_job, find_job_fuzzy, add_note_to_job, update_job_status |
| `.env.example` | Environment template (includes REDIS_URL, AI_TIMEOUT, AI_FALLBACK_MODEL) |
| `entrypoint.sh` | Container startup script: runs collectstatic + migrate before gunicorn |

## Models

### Core Models

**Job** — Central entity representing a job application
- Status flow: SAVED → APPLIED → ASSESSMENT → INTERVIEW → OFFER | REJECTED | GHOSTED | ARCHIVED
- Relations: user (FK), tags (M2M), source (FK)

**Activity** — Typed log entries for job timeline
- Types: status_change, note, email, telegram, reminder
- Always linked to a Job

**Contact** — People linked to jobs (recruiters, interviewers)
- Relations: job (FK), user (FK)

**Tag** — Flexible labels for organizing jobs
- Auto-created, user-scoped

**Source** — Job sources (LinkedIn, Indeed, etc.)
- Auto-lowercase on save

**ProcessedUpdate** — **NEW** DB fallback for Telegram idempotency
- Fields: update_id (unique, indexed), source, created_at
- Used when Redis is unavailable
- Cleanup via `cleanup_processed_updates` management command

## Authentication

### Production (Cloudflare Access)
- Deployed behind Cloudflare Zero Trust
- Middleware reads `Cf-Access-Jwt-Assertion` header
- Verifies JWT against Cloudflare's public keys
- Resolves/creates Django User by email

### Local Development
- `DEBUG=True` → middleware auto-authenticates as first user in DB
- No Cloudflare JWT required locally

### Allauth (Dormant)
- django-allauth is installed but bypassed
- Kept for potential future use (moving away from Cloudflare)
- Templates at `templates/account/login.html`

## Commands

```bash
# Development server
python manage.py runserver

# Configuration
python manage.py check
python manage.py migrate
python manage.py collectstatic

# Telegram
python manage.py setup_telegram_webhook <url>
python manage.py setup_telegram_bot

# Data management
python manage.py seed_sources
python manage.py normalize_sources [--dry-run]
python manage.py populate_test_data [--jobs N]
python manage.py bot_cli

# Email processing
python manage.py process_emails
python manage.py import_email <files...>

# Ghost detection
python manage.py detect_ghosts
python manage.py detect_ghosts --apply
python manage.py detect_ghosts --days 21

# NEW: Idempotency cleanup
python manage.py cleanup_processed_updates
python manage.py cleanup_processed_updates --max-age-hours 48
python manage.py cleanup_processed_updates --dry-run

# Testing
python -m pytest tests/ -v
```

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

## Architecture Notes

- **Middleware order matters:** CloudflareAuthMiddleware must be before AuthenticationMiddleware
- **User isolation:** All queries filter by `user=request.user`
- **HTMX:** Uses django-htmx for partial page updates
- **API:** REST API at `/api/` with DRF — ViewSets for CRUD, separate AI command endpoints at `/api/ai/command/` and `/api/ai/execute/`
- **Models:** Job (core), Activity (typed log entries), Contact (people linked to jobs), Tag (flexible labels), Source (auto-lowercase job sources), **ProcessedUpdate** (Telegram idempotency fallback)
- **JobStatus flow:** SAVED → APPLIED → ASSESSMENT → INTERVIEW → OFFER | REJECTED | GHOSTED | ARCHIVED
- **Serializers:** JobSerializer (read), JobCreateSerializer (write), ContactSerializer, plus read-only Source/Tag/Activity
- **Shared services:** `services.py` provides upsert_job, find_job_fuzzy, add_note_to_job, update_job_status — used by both Telegram and AI command API
- **Idempotency:** `idempotency.py` provides Redis-based deduplication with DB fallback, LLM result caching, and reply deduplication

## Docker Compose Production Setup

### Services

**web** — Django application
- Gunicorn with 6 workers, 2 threads, 120s timeout
- Depends on: db, redis
- Entrypoint (`entrypoint.sh`) runs `collectstatic` + `migrate` before starting gunicorn
- Static files served via shared volume (`message-scheduler_static_volume`)
- Source code bind-mounted from host (`.: /app`)

**db** — PostgreSQL 16
- Persistent volume: `pgdata`
- Health check using `pg_isready`
- Environment vars from `.env` via shell substitution (`${DB_NAME}`, `${DB_USER}`, etc.)

**redis** — Redis 7 Alpine
- Persistent volume: `redis_data`
- Max memory: 64mb with allkeys-lru eviction
- Health check enabled

### Static Files Pipeline

**Critical**: Django 6.0 uses the `STORAGES` dict (not the deprecated `STATICFILES_STORAGE` setting). The staticfiles backend is `CompressedManifestStaticFilesStorage` which:

1. Adds content hashes to filenames (`style.css` → `style.b2ed377733d0.css`)
2. Creates `.gz` compressed versions for each file
3. Generates a `staticfiles.json` manifest mapping original → hashed names

This ensures Cloudflare cache is busted on every deploy (new hash = new URL).

**Flow:**
1. `entrypoint.sh` runs `collectstatic --noinput` on container start
2. Files are written to `/app/staticfiles` (the shared `message-scheduler_static_volume`)
3. Nginx serves `/static/` directly from this volume at `/app/staticfiles/`
4. Whitenoise serves as fallback for hashed files that Nginx may not have yet

**After deploying**, purge Cloudflare cache for `/static/*` to ensure new CSS/JS is served.

### Environment Variables

Required for production:
```env
DEBUG=False
SECRET_KEY=your-secure-key
ALLOWED_HOSTS=job.example.com,web,localhost

# Database
DB_NAME=your-db-name
DB_USER=your-db-user
DB_PASSWORD=your-password
DB_HOST=db
DB_PORT=5432

# Redis (required)
REDIS_URL=redis://redis:6379/0

# Telegram
TELEGRAM_BOT_TOKEN=xxx
TELEGRAM_CHAT_ID=xxx
TELEGRAM_WEBHOOK_SECRET=xxx

# Cloudflare Access
CF_TEAM_DOMAIN=https://yourdomain.cloudflareaccess.com
CF_AUDIENCE=your-audience-tag
```

### Cron Jobs

```bash
# Ghost detection (daily at midnight)
0 0 * * * cd /home/user/jobTracker && /usr/bin/docker compose exec -T web python manage.py detect_ghosts --apply >> /home/user/jobTracker/logs/ghost_detect.log 2>&1

# ProcessedUpdate cleanup (every 6 hours)
0 */6 * * * cd /home/user/jobTracker && /usr/bin/docker compose exec -T web python manage.py cleanup_processed_updates >> /home/user/jobTracker/logs/cleanup.log 2>&1
```

## AI-Native Layer

### Configuration

Add to `.env` to enable AI features:
```env
AI_ENABLED=true
AI_PROVIDER=openai           # openai, cerebras, nvidia, openrouter, gemini
AI_API_KEY=sk-...
AI_MODEL=gpt-4o-mini
AI_TIMEOUT=30                # LLM request timeout in seconds (default: 30)
AI_FALLBACK_MODEL=            # Optional fallback model if primary fails
EMAIL_AI_CONFIDENCE_THRESHOLD=0.6
```

### Provider Modes

Each LLM provider uses a different instructor mode for structured output:

| Provider | Mode | Notes |
|----------|------|-------|
| OpenAI | `Mode.TOOLS` | Tool calling — works with gpt-4o-mini, gpt-4o |
| Cerebras | `Mode.MD_JSON` | JSON in markdown — works with llama3.1-8b |
| NVIDIA | `Mode.MD_JSON` | JSON in markdown |
| OpenRouter | `Mode.TOOLS` | Tool calling |
| Gemini | `Mode.JSON_SCHEMA` | Native JSON schema |

**Error handling:** All LLM calls handle `APITimeoutError` and `RateLimitError` specifically — returning user-friendly errors instead of hanging Gunicorn workers. The `ai_command` endpoint returns 504 (Gateway Timeout) for LLM timeouts and 503 (Service Unavailable) for rate limits.

### Features

- **Telegram:** Native commands (`/start`, `/help`, `/list`, `/add`, `/ask`, `/email_txt`, `/email_html`) plus AI natural language job adding, status updates, notes, queries
- **Email:** AI-powered parsing when regex fails, intent detection (new_application, interview_invite, offer, rejection)
- **URL scraping:** Auto-fetches job posting content from URLs
- **NLP queries:** "Show me all interview stage applications"
- **Conversation context:** Remembers last 5 messages per chat

### Intent Classification

The AI parser uses a 3-stage pipeline:

1. **Stage 1:** Classify intent (add_job, add_note, update_job, query, list_jobs, unknown) with confidence scoring
2. **Stage 2:** Job matching via fuzzy search (rapidfuzz)
3. **Stage 3:** Extract data using intent-specific schemas

Confidence threshold: 0.5 — below this, returns UNKNOWN.

### LLM Error Handling

The AI service handles LLM failures gracefully to prevent Gunicorn worker exhaustion:

- **Timeouts (`APITimeoutError`):** Returns 504 Gateway Timeout from `/api/ai/command/`, catches in `_classify_intent` and returns UNKNOWN intent with `confidence=0.0`
- **Rate limits (`RateLimitError`):** Returns 503 Service Unavailable, catches in `_classify_intent` and returns UNKNOWN with `confidence=0.0`
- **Early detection:** If `_classify_intent` returns confidence=0.0 with timeout/rate-limit reasoning, `parse_command()` short-circuits with a user-friendly error message before making any further LLM calls
- **Configurable timeout:** `AI_TIMEOUT` setting (default: 30s), reduced from previous 120s to prevent worker blocking
- **Reduced retries:** `max_retries=1` on all LLM calls (was 2) to fail faster

### Key Modules

| Module | Purpose |
|--------|---------|
| `jobs/llm_client.py` | Multi-provider LLM client factory (instructor, per-provider mode, configurable timeout) |
| `jobs/ai_schemas.py` | Pydantic models: IntentClassification, NotePayload, JobUpdatePayload, TelegramParseResult |
| `jobs/telegram_ai.py` | 3-stage pipeline with conversation context |
| `jobs/telegram_query.py` | Read-only NLP query handler |
| `jobs/email_ai.py` | Email classification + fuzzy job matching |
| `jobs/services.py` | Shared helpers: find_job_fuzzy, add_note_to_job, update_job_status |
| `jobs/idempotency.py` | Redis deduplication, LLM result cache, reply deduplication |

## Idempotency Layer Details

### Three-Tier Deduplication

**Tier 1: Redis (Primary)**
- Fast in-memory check using SET NX (set if not exists)
- 1-hour TTL on keys
- Returns `True` if update already processed
- Used for: `is_duplicate(update_id)`

**Tier 2: Database (Fallback)**
- `ProcessedUpdate` model with unique constraint on `update_id`
- Used when Redis is unavailable
- Provides durability across Redis restarts

**Tier 3: Graceful Degradation**
- If both Redis and DB fail, returns `False` (allows processing)
- Logs error for monitoring

### LLM Result Caching

Prevents duplicate AI API calls when Telegram retries webhooks:

```python
# Before AI pipeline
cached_result = get_cached_llm_result(update_id)
if cached_result:
    return cached_result  # Skip LLM call

# After AI pipeline
cache_llm_result(update_id, result)  # Store for 30 min
```

### Reply Deduplication

Prevents sending multiple Telegram messages for the same update:

```python
if not is_reply_sent(update_id):
    send_reply(message)
    mark_reply_sent(update_id)
```

### Cleanup

Old `ProcessedUpdate` records should be cleaned up periodically:

```bash
# Default: remove records older than 24 hours
python manage.py cleanup_processed_updates

# Custom age
python manage.py cleanup_processed_updates --max-age-hours 48

# Preview only (dry run)
python manage.py cleanup_processed_updates --dry-run
```

Recommended cron: Every 6 hours
```
0 */6 * * * cd /app && python manage.py cleanup_processed_updates
```

## Redis Configuration

### Connection

Uses `settings.REDIS_URL` (from `REDIS_URL` env var):
```python
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
```

### Docker Compose

```yaml
redis:
  image: redis:7-alpine
  volumes:
    - redis_data:/data
  command: redis-server --maxmemory 64mb --maxmemory-policy allkeys-lru
  healthcheck:
    test: ["CMD", "redis-cli", "ping"]
    interval: 5s
    timeout: 3s
    retries: 5
```

### Connection Handling

`get_redis_client()` caches the Redis client but pings before each use to detect stale connections:
```python
def get_redis_client():
    if _redis_client is not None:
        try:
            _redis_client.ping()
            return _redis_client
        except:
            pass  # Will create new client
    # Create and cache new client
```

## Important Implementation Notes

### Webhook Idempotency Order

The Telegram webhook handler (`telegram_views.py`) uses idempotency in this order:

1. Check `is_duplicate(update_id)` — if True, return 200 immediately
2. Try to get cached LLM result
3. If no cache, run AI pipeline
4. Cache LLM result
5. Process the action (create job, add note, etc.)
6. Check `is_reply_sent(update_id)` before sending reply
7. Mark reply as sent with `mark_reply_sent(update_id)`

This ensures:
- Duplicate webhooks are rejected at the entry point
- Expensive LLM calls are cached
- User only sees one reply per update

### Migration Required

The `ProcessedUpdate` model was added in migration `0006_add_processed_update.py`. This migration must be applied:

```bash
python manage.py migrate
# or with Docker:
docker compose exec web python manage.py migrate
```

### Redis is Required

Redis is now a **required** dependency (not optional). Without Redis:
- Telegram idempotency falls back to DB (slower)
- LLM result caching is disabled
- Each webhook retry will trigger fresh LLM calls

Always ensure Redis is running in production.
