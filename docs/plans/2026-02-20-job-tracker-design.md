# JobTracker — Personal Job Search CRM

## Overview

A personal Job Search CRM that tracks jobs as entities across all job boards. Instead of scraping sites, jobs enter the system primarily through email parsing, with manual entry as fallback. A Django-powered dashboard provides Kanban, list, and analytics views.

Designed with a "secretly generic" data model (JSONField, polymorphic activity log, tag system) so future domains (investments, learning) can reuse the same patterns without refactoring.

## Architecture

```
Email (forwarded) ──→ Django Ingest API ──→ PostgreSQL
Manual entry ───────→ Django Ingest API ──→     ↓
                                           Dashboard (Django templates + HTMX + Chart.js)
```

## Tech Stack

- **Backend:** Django + DRF
- **Frontend:** Django templates + HTMX + Chart.js
- **Database:** PostgreSQL
- **Auth:** Django session auth (personal tool, single user)
- **Deployment:** Self-hosted VPS with custom domain

## Data Model

### Job

| Field            | Type         | Notes                                |
|------------------|--------------|--------------------------------------|
| id               | UUID         | Primary key                          |
| title            | CharField    |                                      |
| company          | CharField    |                                      |
| location         | CharField    | Nullable                             |
| source           | ForeignKey   | → Source                             |
| source_url       | URLField     | Nullable, unique for deduplication   |
| status           | CharField    | Choices enum                         |
| salary_range     | CharField    | Nullable, free text                  |
| notes            | TextField    | Nullable                             |
| priority         | IntegerField | 1-5, default 3                       |
| applied_at       | DateTimeField| Nullable                             |
| last_activity_at | DateTimeField| Auto-updated                         |
| extra            | JSONField    | Flexible fields for future extension |
| created_at       | DateTimeField| Auto                                 |
| updated_at       | DateTimeField| Auto                                 |

### Statuses

```
saved → applied → assessment → interview → offer → rejected → ghosted → archived
```

### Activity

| Field       | Type         | Notes                                      |
|-------------|--------------|---------------------------------------------|
| id          | UUID         | Primary key                                 |
| job         | ForeignKey   | → Job                                       |
| type        | CharField    | status_change / note / email / reminder     |
| description | TextField    |                                              |
| created_at  | DateTimeField| Auto                                        |

### Contact

| Field   | Type        | Notes           |
|---------|-------------|-----------------|
| id      | UUID        | Primary key     |
| name    | CharField   |                 |
| company | CharField   | Nullable        |
| role    | CharField   | Nullable        |
| email   | EmailField  | Nullable        |
| jobs    | ManyToMany  | → Job           |

### Tag

| Field | Type       | Notes       |
|-------|------------|-------------|
| id    | UUID       | Primary key |
| name  | CharField  | Unique      |
| jobs  | ManyToMany | → Job       |

### Source

| Field | Type      | Notes                                      |
|-------|-----------|--------------------------------------------|
| id    | UUID      | Primary key                                |
| name  | CharField | wellfound / linkedin / instahyre / email / manual / other |

## Ingestion Methods

### Email Parser (Primary)

1. Gmail filter auto-forwards job-related emails to `jobs@<domain>`
2. Django receives emails at a dedicated endpoint or via a mail processing script
3. Parser extracts: sender domain → source, subject → job title/company, body → status clues
4. Matching logic:
   - If source_url found in email body matches existing job → update status
   - Otherwise → create new job with status `applied`
5. Creates Activity record for every email processed

### Manual Add

- Form on dashboard: title, company, location, source, url, tags, notes
- Creates job with status `saved`

## Dashboard Views

### Kanban Board (Main View)

- Columns: saved | applied | assessment | interview | offer | rejected | ghosted
- Drag-drop cards between columns via HTMX PATCH requests
- Cards show: title, company, source, days since last activity

### List View

- Sortable/filterable table
- Filters: status, source, tags, date range
- Quick actions: change status, add note

### Job Detail

- Full job info (editable)
- Activity timeline (all status changes, notes, emails)
- Add note form
- Tags management
- Contact linking

### Analytics Page

- Applications per week (bar chart)
- Response rate (% of applications with any reply)
- Interview conversion rate (% responses → interview)
- Average response time
- Best source (which board yields most interviews)
- Ghost rate (% that go silent)
- All rendered via Chart.js

## Auth

Django session-based auth. Single user, personal tool. Simple login page.

---

## V2 Roadmap (Deferred)

### Bookmarklet

One-click save from any job board. JS snippet extracts page title + URL, sends to `/api/ingest/bookmarklet/`. Creates a `saved` job instantly. Works on any site.

### Playwright Scrapers

Background sync scripts for specific boards:
- `sync_wellfound` — fetch saved/applied jobs from Wellfound
- `sync_linkedin` — fetch saved jobs from LinkedIn
- `sync_instahyre` — fetch applied jobs from Instahyre

Run via cron daily. Upsert by source_url to avoid duplicates.

### Automation Engine

Django management commands run via cron:

- **Follow-up reminder:** If status = `applied` and 7 days since last activity → create reminder Activity
- **Ghost detection:** If 14 days silence → auto-mark as `ghosted`

### Future Features

- Resume version tracking (attach resume used per application)
- AI auto-summarize job descriptions
- Resume ↔ job match score
- Auto-generate tailored cover letter
- Interview prep context
- Referral tracker
- Chrome extension (replaces bookmarklet)
- Telegram/notification reminders
