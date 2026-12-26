# Enhanced Analytics Dashboard Design

**Date:** 2025-04-09  
**Status:** Approved  
**Approach:** Expand existing `/analytics/` page with toggleable chart sections

---

## Overview

The current analytics dashboard shows only a weekly bar chart. This design adds comprehensive time-series analytics while keeping the UI clean via toggleable chart sections.

---

## Layout (Top → Bottom)

### 1. Summary Cards Row (Always Visible)

| Card | Value |
|------|-------|
| Today | Applications submitted today |
| This Week | Applications this week (Mon–Sun) |
| This Month | Applications this month |
| Total Applications | All-time count |
| Response Rate | % of applied jobs that got any response |
| Interview Rate | % of responses that became interviews |
| Ghost Rate | % of applied jobs with no response |

### 2. Filter Bar (Sticky)

Toggle switches for each chart section. State persisted to `localStorage`.

- ☐ Weekly Applications
- ☐ Monthly Timeline
- ☐ By Source
- ☐ Pipeline Status
- ☐ Response Time
- ☐ Activity Heatmap
- ☐ Velocity Trend

### 3. Chart Sections (Toggleable)

| Chart | Type | Description |
|-------|------|-------------|
| **Weekly Applications** | Bar chart | Existing — last 8 weeks of applications |
| **Monthly Timeline** | Line/area chart | Applications per day/week over last 3–6 months |
| **By Source** | Horizontal bar | Applications per source (LinkedIn, referrals, etc.) |
| **Pipeline Status** | Horizontal bar | Count of jobs in each status (saved, applied, interview, offer, rejected, ghosted) |
| **Response Time** | Stat cards | Avg days: applied→response, applied→interview, interview→offer |
| **Activity Heatmap** | CSS grid heatmap | Applications by day-of-week + hour-of-day |
| **Velocity Trend** | Line chart | Rolling 7-day application count — is your pace increasing or slowing? |

---

## Data Model Queries

### Date Fields
- `Job.applied_at` — primary date for all time-series (when user actually applied)
- `Job.created_at` — fallback when `applied_at` is null

### Status Field
- Pipeline breakdown: group by `Job.status`
- Choices: saved, applied, assessment, interview, offer, rejected, ghosted, archived

### Source Field
- Source performance: group by `Job.source`

### Activity Model
- `Activity.type = "status_change"` — used to calculate response time
- Track time deltas between status transitions

---

## Technical Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Chart Library | Chart.js | Already loaded in project, no new deps |
| Heatmap | CSS Grid | No library needed for 7×24 grid |
| State Persistence | localStorage | Survives page reload, no server state needed |
| Aggregation | Server-side | Django view computes all stats, passes JSON |
| New Dependencies | None | Use existing stack |

---

## View Changes

File: `jobs/views.py` — `analytics()` function

New computed data:
- Today/Week/Month counts (filter `applied_at` by date ranges)
- Pipeline status breakdown (`values('status').annotate(Count('id'))`)
- Response time averages (query Activity status_changes, compute date deltas)
- Heatmap data (group by `applied_at__week_day` and `applied_at__hour`)
- Velocity data (rolling 7-day windows using `TruncDate` and window functions)
- Monthly timeline (daily or weekly buckets over 3–6 months)

---

## Template Changes

File: `templates/analytics/dashboard.html`

- Add summary cards for Today/Week/Month
- Add filter bar with toggle switches
- Wrap each chart in a conditional container (shown/hidden based on toggle state)
- Add JavaScript for localStorage persistence
- New Chart.js instances for: monthly timeline, pipeline status, velocity trend
- CSS grid heatmap for activity patterns

---

## File Changes Summary

| File | Change |
|------|--------|
| `jobs/views.py` | Expand `analytics()` view with new aggregations |
| `templates/analytics/dashboard.html` | Add cards, filter bar, new charts, toggle JS |
| `static/css/dashboard.css` (optional) | Styles for filter bar, toggle switches, heatmap |

---

## Future Considerations

- **Drill-down**: Click a bar to see the jobs in that time period
- **Export**: Download CSV/JSON of current view
- **Comparisons**: "This week vs last week" indicators
- **Goals**: Set weekly application targets, show progress

---

## Why Not Django Admin?

Django admin is for CRUD, not analytics:
- No time-series charts
- No aggregation by default
- No date-range filtering on stats
- No dashboard view

The enhanced analytics page is purpose-built for job search visibility.
