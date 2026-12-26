# JobTracker Implementation Review Feedback

> Document to track all feedback from code reviews across Tasks 1-14

---

## Task 1: Project Scaffolding

**Status:** Minor Issues

### Issues

1. **Version mismatch** (Minor)
   - Requested Django 5.x but installed Django 6.0.2 : it is fine, using latest django is recommended
   - May be intentional but deviates from spec

2. **DB config inconsistency** (Minor)
   - settings.py uses `DB_NAME`, `DB_USER`, etc.
   - .env.example uses `DATABASE_URL` (connection string)
   - Should be consistent

---

## Task 2: Data Models

**Status:** ✅ No Issues

All models match spec exactly, admin registration correct, tests pass.

---

## Task 3: DRF Serializers & API Endpoints

**Status:** Needs Fix

### Issues

1. **ActivityViewSet missing queryset** (Critical)
   - File: `jobs/api_views.py:19-24`
   - The ViewSet doesn't define a `queryset` attribute
   - Will cause errors when accessing `/api/activities/` endpoints
   - Fix: Add `queryset = Activity.objects.all()` to the class
: when are we accesing activity view right now?
---

## Task 4: Django Templates Base + Auth Views

**Status:** Needs Fix

### Issues

1. **login.html doesn't extend base.html**
   - File: `templates/registration/login.html`
   - Inconsistent with other templates
   - Should extend `base.html`

---

## Task 5: Manual Job Add (Form View)

**Status:** ✅ No Issues

---

## Task 6: Job Detail View + Activity Timeline

**Status:** Minor Issue

### Issues

1. **Activities not ordered** (Minor)
   - File: `jobs/views.py:125`
   - Activities fetched without ordering, may show oldest first
   - Fix: Add `.order_by("-created_at")`

---

## Task 7: Kanban Board View

**Status:** Critical Issues

### Issues

1. **Missing PATCH API endpoint** (Critical)
   - File: `templates/jobs/kanban.html:37`
   - JS makes PATCH to `/api/jobs/{jobId}/` but no route exists
   - Kanban drag-drop will fail
   - Need to add API endpoint to handle status updates

2. **N+1 Query Problem** (Performance)
   - File: `jobs/views.py:19`
   - `jobs.filter(status=status)` called inside loop
   - Should prefetch jobs grouped by status

3. kanban board is not spanning horizontally, not overflowing, its just showing 3 columns and then next 2 oclumns are at the next hori line, hsoudlt all columns be in same row?
---


## Task 8: List View with Filters

**Status:** Needs Fix

### Issues

1. **Inconsistent archived job filtering**
   - `job_list` shows ALL jobs including archived
   - `kanban` excludes archived - inconsistent
   - Fix: Add `.exclude(status="archived")` to job_list

2. **Missing test coverage**
   - Only 2 tests exist
   - Missing: source filter, search filter, HTMX tests

3. **No empty state handling**
   - Empty table shows no message to user

---

## Task 9: Analytics Dashboard

**Status:** Needs Fix

### Issues

1. **Chart type mismatch**
   - Spec says "doughnut" for jobs by source
   - Code uses `bar` with `indexAxis: 'y'`
   - Should be `type: 'doughnut'`

2. **Missing "applied" stat display**
   - View calculates `applied` count but template doesn't display it

---

## Tasks 10-14: Email Ingestion through Deployment

### Task 10: Email Ingestion
**Status:** ✅ Fixed during development

### Task 11: Job Edit View
UI not consistent with add job page, buttons are very large, basically styling is not same as add job
**Status:** ✅ No Issues

### Task 12: Styling & Polish
**Status:** Needs Fix

### Issues

1. **Status colors invisible** (Critical)
   - File: `static/css/style.css:7-9`
   - `--status-applied`, `--status-assessment`, `--status-interview` all set to `#fff` (white)
   - Same as foreground - invisible on black background
   - Need distinct colors (e.g., cyan, yellow, purple)

2. **Dropdown options invisible** (Critical - User Reported)
   - File: `static/css/style.css:61-68`
   - `select` has transparent bg with white text
   - Browser dropdown options have white background by default
   - White options + white text = invisible
   - Fix: Add `select option { background: #000; color: #fff; }`

### Task 13: Cron Setup
**Status:** ✅ No Issues

### Task 14: Deployment Configuration
**Status:** ✅ No Issues

---

## Summary of Issues to Fix

| Task | Severity | Issue |
|------|----------|-------|
| 1 | Minor | Django version, DB config |
| 3 | Critical | ActivityViewSet missing queryset |
| 4 | Important | login.html doesn't extend base.html |
| 6 | Minor | Activities not ordered |
| 7 | Critical | Missing PATCH endpoint for kanban |
| 7 | Performance | N+1 query in kanban |
| 8 | Important | Missing archived filter |
| 8 | Minor | Missing tests |
| 8 | Minor | No empty state |
| 9 | Important | Chart type mismatch |
| 9 | Minor | Missing applied stat |
| 12 | Critical | Status colors invisible |
| 12 | Critical | Dropdown options invisible |

other issues:
logout page gives 405 http://127.0.0.1:8000/accounts/logout/
Method Not Allowed (GET): /accounts/logout/
[20/Feb/2026 19:12:55] "GET /accounts/logout/ HTTP/1.1" 405 0
why would you do a get request for logout, gmail can prefetch get requetss so never do get requsts on such things which you dnt want users to intentioanlly clicking
need a script to popukate test data to test entire platform.
also, can I import real html emails to test data to see how the parsing will look like on my platofrm, is this correct way to test them? if yes, need populating script to accept email htmls as well