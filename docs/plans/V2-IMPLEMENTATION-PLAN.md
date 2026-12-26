# JobTracker V2 Implementation Plan

**Status:** Ghost Detection ✅ COMPLETE | All other items pending

## Overview

This document outlines the implementation plan for all remaining V2 features. Features are organized by priority and complexity.

---

## Completed ✅

- [x] Ghost Detection — 14 days silence → auto-mark as ghosted
  - Command: `python manage.py detect_ghosts [--apply] [--days N]`

---

## Priority 1: High-Impact, Low-Effort

### 1. Follow-up Reminders

**What:** Create reminder Activity when job is in `applied` status for 7 days with no activity.

**Why:** Proactive follow-up increases response rate.

**Implementation:**
- New management command: `send_reminders`
- Cron: Daily at 9 AM
- Logic:
  ```
  FOR each job WHERE status = 'applied' 
    AND latest_activity.created_at < (now - 7 days)
    AND no REMINDER activity in last 7 days
  CREATE Activity(type='reminder', description="Consider following up on this application")
  ```

**Files:**
- `jobs/management/commands/send_reminders.py` (new)
- Update `README.md` cron section
- Update `AGENTS.md` commands section

**Effort:** 1-2 hours

**Priority:** HIGH — directly impacts job search success

---

### 2. Bookmarklet

**What:** One-click "Save Job" button that works on any job board.

**Why:** Manual entry is friction. Bookmarklet is instant.

**Implementation:**
1. Create `/api/ingest/bookmarklet/` endpoint
   - Accepts: `title`, `company`, `source_url`, `source` (optional)
   - Returns: JSON with created job ID
   - Auth: Session cookie or API key

2. Generate bookmarklet JavaScript:
   ```javascript
   javascript:(function(){
     fetch('https://yourdomain.com/api/ingest/bookmarklet/', {
       method: 'POST',
       headers: {'Content-Type': 'application/json'},
       body: JSON.stringify({
         title: document.title,
         company: document.querySelector('.company-name')?.textContent || '',
         source_url: window.location.href,
         source: 'bookmarklet'
       })
     });
   })();
   ```

3. Add UI button on job detail page to copy bookmarklet

**Files:**
- `jobs/views_api.py` — add bookmarklet endpoint
- `templates/jobs/job_detail.html` — add "Copy Bookmarklet" button
- `README.md` — add bookmarklet setup instructions

**Effort:** 2-3 hours

**Priority:** HIGH — improves data entry speed

---

## Priority 2: Medium-Impact, Medium-Effort

### 3. Playwright Scrapers

**What:** Background sync scripts for job boards (Wellfound, LinkedIn, Instahyre).

**Why:** Pull data automatically instead of manual entry.

**Implementation:**

#### Common Pattern:
- Use Playwright to log in and scrape job listings
- Store credentials in environment variables
- Cron: Daily at 2 AM
- Upsert by `source_url` to avoid duplicates

#### 3a. Wellfound Sync
```
URL: https://wellfound.com/api/v1/users/{user_id}/jobs
Extract: title, company, status, source_url
```

#### 3b. LinkedIn Sync
```
Challenge: LinkedIn requires authentication + has anti-bot measures
Solution: Use LinkedIn's "Saved Jobs" export or unofficial API
Alternative: Scrape publicly available job listings
```

#### 3c. Instahyre Sync
```
URL: https://www.instahyre.com/dashboard/
Extract: job title, company, status, source_url
```

**Files:**
- `jobs/management/commands/sync_wellfound.py` (new)
- `jobs/management/commands/sync_linkedin.py` (new)
- `jobs/management/commands/sync_instahyre.py` (new)
- `config/settings.py` — add credentials
- `README.md` — add scraper setup

**Dependencies:**
```bash
pip install playwright
playwright install chromium
```

**Effort:** 6-8 hours (3 scrapers × 2-3 hours each)

**Priority:** MEDIUM — saves manual work but requires maintenance

**Note:** Each job board has different auth/anti-bot challenges. Start with Wellfound (simplest API), then LinkedIn, then Instahyre.

---

### 4. Resume Version Tracking

**What:** Attach resume used per application, track versions.

**Why:** Different jobs need tailored resumes. Track which resume worked.

**Implementation:**

#### Data Model:
```python
class Resume(models.Model):
    id = UUIDField(primary_key=True)
    user = ForeignKey(User)
    name = CharField(max_length=255)  # "Software Engineer - Google"
    file = FileField(upload_to='resumes/')
    version = IntegerField(default=1)
    created_at = DateTimeField(auto_now_add=True)

class Job(models.Model):
    # Add field:
    resume = ForeignKey(Resume, null=True, blank=True)
```

#### UI:
- Resume upload page: `/resumes/`
- On job create/edit: select which resume to use
- Job detail: show attached resume

**Files:**
- `jobs/models.py` — add Resume model, update Job model
- `jobs/admin.py` — register Resume model
- `jobs/views.py` — add resume CRUD views
- `jobs/forms.py` — add ResumeForm
- `jobs/urls.py` — add resume routes
- `templates/jobs/resume_list.html` (new)
- `templates/jobs/resume_form.html` (new)

**Migration:** `python manage.py makemigrations` + `python manage.py migrate`

**Effort:** 4-5 hours

**Priority:** MEDIUM — useful for tracking but not critical

---

### 5. AI Auto-Summarize Job Descriptions

**What:** When job URL is added, automatically fetch and summarize the posting.

**Why:** Save time reading full job descriptions.

**Implementation:**

1. When `source_url` is saved:
   - Fetch page content via requests/BeautifulSoup
   - Send to AI: "Summarize this job posting in 3 bullet points"
   - Store summary in `job.notes` or `job.extra['summary']`

2. New service: `jobs/job_summarizer.py`
   ```python
   def summarize_job_url(url: str, client, model: str) -> str:
       content = fetch_job_page(url)
       summary = client.chat.completions.create(
           messages=[{"role": "user", "content": f"Summarize:\n{content}"}]
       )
       return summary.choices[0].message.content
   ```

3. Update `services.upsert_job()` to auto-summarize if AI is enabled

**Files:**
- `jobs/job_summarizer.py` (new)
- `jobs/services.py` — update upsert_job
- `config/settings.py` — add `AI_SUMMARIZE_AUTO=True`

**Dependencies:**
```bash
pip install beautifulsoup4 requests-html
```

**Effort:** 3-4 hours

**Priority:** MEDIUM — nice-to-have, depends on URL scraping

---

## Priority 3: High-Impact, High-Effort

### 6. Resume ↔ Job Match Score

**What:** Score how well a resume matches a job description (ATS optimization).

**Why:** Know which applications are strongest before sending.

**Implementation:**

1. AI-powered matching:
   ```python
   def calculate_match_score(resume_text: str, job_description: str, client) -> float:
       response = client.chat.completions.create(
           messages=[{
               "role": "system",
               "content": "You are an ATS expert. Score 0-100 how well resume matches job. Return just the number."
           }, {
               "role": "user", 
               "content": f"Resume:\n{resume_text}\n\nJob:\n{job_description}"
           }]
       )
       return float(response.choices[0].message.content)
   ```

2. UI:
   - On job detail: "Score My Resume" button
   - Display score: 0-100 with breakdown

3. Score caching:
   - Store in `job.extra['match_score']`
   - Re-score when job updates

**Files:**
- `jobs/match_score.py` (new)
- `jobs/views.py` — add score endpoint
- `jobs/api_views.py` — add API endpoint
- `templates/jobs/job_detail.html` — add score UI

**Effort:** 4-5 hours

**Priority:** HIGH VALUE — core differentiator for job search

---

### 7. Auto-Generate Tailored Cover Letter

**What:** Generate cover letter tailored to job description using AI.

**Why:** Cover letters are time-consuming. AI generates drafts instantly.

**Implementation:**

1. Endpoint: `POST /api/jobs/{id}/cover-letter/`
2. Inputs: Job data + attached resume
3. Output: Markdown cover letter text
4. Prompt template:
   ```
   Write a professional cover letter for:
   - Position: {job.title}
   - Company: {job.company}
   - Job Description: {job_description}
   - My Background: {resume_text}
   
   Format as markdown. Keep under 400 words.
   ```

**Files:**
- `jobs/cover_letter.py` (new)
- `jobs/api_views.py` — add endpoint
- `templates/jobs/cover_letter.html` (new) — display/edit generated letter

**Effort:** 3-4 hours

**Priority:** HIGH VALUE — directly saves time on applications

---

### 8. Interview Prep Context

**What:** Generate prep notes when job moves to interview stage.

**Why:** Prepare better for interviews automatically.

**Implementation:**

1. When job status changes to `interview`:
   - Fetch job description (if URL stored)
   - Generate:
     - Key requirements from job posting
     - Likely interview questions
     - Notes field: "Based on the job posting, prepare for..."

2. Store in `job.extra['interview_prep']`

3. Display on job detail page when status is interview

**Files:**
- `jobs/interview_prep.py` (new)
- `jobs/services.py` — update job status change logic
- `templates/jobs/job_detail.html` — add prep section

**Effort:** 3-4 hours

**Priority:** MEDIUM — useful but can be done manually

---

## Priority 4: Future/Nice-to-Have

### 9. Referral Tracker

**What:** Track referrals — who referred you, status, thank-you notes.

**Why:** Manage referral relationships and follow-ups.

**Implementation:**

#### Data Model:
```python
class Referral(models.Model):
    id = UUIDField(primary_key=True)
    job = ForeignKey(Job)
    contact = ForeignKey(Contact)  # Person who referred
    referred_at = DateTimeField()
    referral_status = CharField(choices=['pending', 'sent', 'interview', 'hired', 'declined'])
    notes = TextField()
    created_at = DateTimeField(auto_now_add=True)
```

#### UI:
- On job detail: "Add Referral" button
- Referral section showing referrer info and status

**Effort:** 3-4 hours

**Priority:** LOW — niche use case

---

### 10. Telegram/Notification Reminders

**What:** Send reminders via Telegram when follow-ups are due.

**Why:** Notifications ensure action, not just Activity logging.

**Implementation:**

1. When reminder Activity is created:
   - Send Telegram message via bot API
   - Message: "Reminder: Follow up on {job.title} @ {job.company}"

2. New service: `jobs/telegram_notifier.py`
   ```python
   def send_reminder_notification(job: Job, user: User):
       chat_id = user.profile.telegram_chat_id
       message = f"🔔 Follow up: {job.title} @ {job.company}"
       send_telegram_message(chat_id, message)
   ```

**Files:**
- `jobs/telegram_notifier.py` (new)
- Update `send_reminders` command to call notifier

**Effort:** 2-3 hours

**Priority:** MEDIUM — improves reminder visibility

---

### 11. Chrome Extension

**What:** Full Chrome extension replacing bookmarklet.

**Why:** Better UX, works offline, can capture more data.

**Implementation:**

**Structure:**
```
chrome-extension/
├── manifest.json
├── background.js
├── popup.html
├── popup.js
├── content.js  # Extracts data from job pages
└── icons/
```

**Features:**
- Popup with job details (editable)
- One-click save button
- Source detection (auto-detect LinkedIn, Wellfound, etc.)
- History of saved jobs
- Sync with jobTracker API

**Effort:** 10-15 hours

**Priority:** LOW — bookmarklet covers 80% of use case

---

## Implementation Order

### Recommended Sequence:

1. **Follow-up Reminders** (1-2 hrs) — High impact, easy
2. **Bookmarklet** (2-3 hrs) — High impact, easy
3. **Resume Version Tracking** (4-5 hrs) — Medium impact
4. **AI Auto-Summarize** (3-4 hrs) — Medium impact, depends on URL scraping
5. **Resume ↔ Job Match Score** (4-5 hrs) — High value
6. **Auto-Generate Cover Letter** (3-4 hrs) — High value
7. **Interview Prep Context** (3-4 hrs) — Medium impact
8. **Telegram Notifications** (2-3 hrs) — Medium impact
9. **Referral Tracker** (3-4 hrs) — Low priority
10. **Playwright Scrapers** (6-8 hrs) — Maintenance burden, do last
11. **Chrome Extension** (10-15 hrs) — Nice-to-have

---

## Technical Notes

### AI Integration
All AI features use the existing `jobs/llm_client.py` multi-provider system:
- Configurable via `AI_PROVIDER`, `AI_API_KEY`, `AI_MODEL`
- 30-second timeout
- Supports: OpenAI, Cerebras, NVIDIA, OpenRouter, Gemini

### Auth for New Endpoints
- Bookmarket/API endpoints: Use API key in header (`X-API-Key`)
- Add to User model or settings
- Existing Telegram/web auth unchanged

### Database Migrations
New models require migrations:
```bash
python manage.py makemigrations
python manage.py migrate
```

### Testing
Each feature should include:
- Unit tests in `tests/`
- Manual testing checklist
- Error handling verification

---

## Cost Estimates

### API Costs (OpenAI GPT-4o-mini):
- Summarize job: ~$0.001 per job
- Match score: ~$0.002 per job
- Cover letter: ~$0.005 per job
- Interview prep: ~$0.003 per job

**Monthly estimate (20 jobs/day):** ~$2-5/month

### Hosting:
- No additional servers needed
- All run as cron commands on existing VPS
- Storage: ~1MB per resume uploaded

---

## Maintenance

### Playwright Scrapers
- Job boards change layouts frequently
- Budget 2-4 hours/month for scraper maintenance
- Consider using official APIs when available

### AI Features
- Monitor output quality
- Adjust prompts quarterly
- Track user feedback

---

*Document generated: 2026-04-10*
*Last updated: 2026-04-10*
