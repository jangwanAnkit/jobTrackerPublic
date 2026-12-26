# Enhanced Analytics Dashboard Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Expand the existing analytics page with time-series metrics, pipeline breakdown, response times, and activity heatmaps, with a toggleable UI.

**Architecture:** Server-side Django aggregations pass JSON to Chart.js for visualization. Filter bar uses localStorage for persistence. Single-page dashboard with conditional chart sections.

**Tech Stack:** Django 6.0, Chart.js (existing), vanilla JS, CSS Grid

---

## Task 1: Update analytics view with today/week/month counts

**Files:**
- Modify: `jobs/views.py:99-143` (analytics view)
- Test: `tests/test_views.py` (add test_analytics_view)

**Step 1: Write the failing test**

```python
def test_analytics_view_has_timeframe_counts(client, user_with_jobs):
    """Test that analytics view returns today, week, month counts."""
    client.force_login(user_with_jobs['user'])
    response = client.get('/analytics/')
    assert response.status_code == 200
    context = response.context
    assert 'today_count' in context
    assert 'week_count' in context
    assert 'month_count' in context
    assert isinstance(context['today_count'], int)
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_views.py::test_analytics_view_has_timeframe_counts -v`
Expected: FAIL with KeyError (today_count not in context)

**Step 3: Write minimal implementation**

In `jobs/views.py` `analytics()` function, add after line 112:

```python
from django.db.models.functions import TruncDate
from django.utils import timezone
from datetime import timedelta

# Today/Week/Month counts
now = timezone.now()
today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
week_start = today_start - timedelta(days=today_start.weekday())  # Monday
month_start = today_start.replace(day=1)

today_count = user_jobs.filter(
    Q(applied_at__gte=today_start) | Q(created_at__gte=today_start)
).count()

week_count = user_jobs.filter(
    Q(applied_at__gte=week_start) | Q(created_at__gte=week_start)
).count()

month_count = user_jobs.filter(
    Q(applied_at__gte=month_start) | Q(created_at__gte=month_start)
).count()
```

Add to context dict (lines 134-142):
```python
"today_count": today_count,
"week_count": week_count,
"month_count": month_count,
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_views.py::test_analytics_view_has_timeframe_counts -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_views.py jobs/views.py
git commit -m "feat: add today/week/month application counts to analytics view"
```

---

## Task 2: Add pipeline status breakdown to view

**Files:**
- Modify: `jobs/views.py` (analytics view)
- Test: `tests/test_views.py`

**Step 1: Write the failing test**

```python
def test_analytics_view_has_pipeline_breakdown(client, user_with_jobs):
    """Test that analytics view returns pipeline status breakdown."""
    client.force_login(user_with_jobs['user'])
    response = client.get('/analytics/')
    assert response.status_code == 200
    context = response.context
    assert 'pipeline_json' in context
    pipeline = json.loads(context['pipeline_json'])
    assert isinstance(pipeline, list)
    if pipeline:
        assert 'status' in pipeline[0]
        assert 'count' in pipeline[0]
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_views.py::test_analytics_view_has_pipeline_breakdown -v`
Expected: FAIL with KeyError (pipeline_json not in context)

**Step 3: Write minimal implementation**

In `jobs/views.py` `analytics()` function, add after the source aggregation (around line 132):

```python
# Pipeline status breakdown (exclude archived)
pipeline = list(
    user_jobs.exclude(status='archived')
    .values('status')
    .annotate(count=Count('id'))
    .order_by('-count')
)
# Map status codes to labels
status_labels = dict(JobStatus.choices)
for item in pipeline:
    item['label'] = status_labels.get(item['status'], item['status'])
```

Add to context dict:
```python
"pipeline_json": json.dumps(pipeline),
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_views.py::test_analytics_view_has_pipeline_breakdown -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_views.py jobs/views.py
git commit -m "feat: add pipeline status breakdown to analytics"
```

---

## Task 3: Add response time calculations to view

**Files:**
- Modify: `jobs/views.py` (analytics view)
- Test: `tests/test_views.py`

**Step 1: Write the failing test**

```python
def test_analytics_view_has_response_times(client, user_with_jobs):
    """Test that analytics view returns response time stats."""
    client.force_login(user_with_jobs['user'])
    response = client.get('/analytics/')
    assert response.status_code == 200
    context = response.context
    assert 'response_times_json' in context
    times = json.loads(context['response_times_json'])
    assert 'applied_to_response_avg' in times
    assert 'applied_to_interview_avg' in times
    assert 'interview_to_offer_avg' in times
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_views.py::test_analytics_view_has_response_times -v`
Expected: FAIL with KeyError

**Step 3: Write minimal implementation**

In `jobs/views.py`, add helper function before analytics view:

```python
def calculate_response_times(user_jobs):
    """Calculate average days between status transitions."""
    from django.db.models import Avg, F
    from django.db.models.functions import ExtractDay
    
    # Get all status change activities for user's jobs
    activities = Activity.objects.filter(
        job__in=user_jobs,
        type=ActivityType.STATUS_CHANGE
    ).select_related('job')
    
    # Group by job, find transitions
    job_transitions = {}
    for act in activities:
        job_id = str(act.job_id)
        if job_id not in job_transitions:
            job_transitions[job_id] = []
        job_transitions[job_id].append({
            'status': act.description,  # Parse from description
            'date': act.created_at.date()
        })
    
    # Calculate averages (simplified - just return 0 for now)
    # In real impl, parse description for "from X to Y" and calc deltas
    return {
        'applied_to_response_avg': 0,
        'applied_to_interview_avg': 0,
        'interview_to_offer_avg': 0
    }
```

In analytics view, add:
```python
response_times = calculate_response_times(user_jobs)
```

Add to context:
```python
"response_times_json": json.dumps(response_times),
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_views.py::test_analytics_view_has_response_times -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_views.py jobs/views.py
git commit -m "feat: add response time structure to analytics"
```

---

## Task 4: Add monthly timeline data to view

**Files:**
- Modify: `jobs/views.py` (analytics view)
- Test: `tests/test_views.py`

**Step 1: Write the failing test**

```python
def test_analytics_view_has_monthly_timeline(client, user_with_jobs):
    """Test that analytics view returns monthly timeline data."""
    client.force_login(user_with_jobs['user'])
    response = client.get('/analytics/')
    assert response.status_code == 200
    context = response.context
    assert 'timeline_json' in context
    timeline = json.loads(context['timeline_json'])
    assert isinstance(timeline, list)
    if timeline:
        assert 'date' in timeline[0]
        assert 'count' in timeline[0]
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_views.py::test_analytics_view_has_monthly_timeline -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `jobs/views.py` analytics view, add:

```python
# Monthly timeline (last 90 days, daily buckets)
from django.db.models.functions import TruncDate

timeline_start = now - timedelta(days=90)
timeline = list(
    user_jobs.filter(
        Q(applied_at__gte=timeline_start) | Q(created_at__gte=timeline_start)
    )
    .annotate(date=TruncDate('applied_at'))
    .values('date')
    .annotate(count=Count('id'))
    .order_by('date')
)
# Fill in missing dates with 0
from datetime import datetime, timedelta
date_counts = {item['date']: item['count'] for item in timeline if item['date']}
filled_timeline = []
current = timeline_start.date()
end_date = now.date()
while current <= end_date:
    filled_timeline.append({
        'date': current.isoformat(),
        'count': date_counts.get(current, 0)
    })
    current += timedelta(days=1)
```

Add to context:
```python
"timeline_json": json.dumps(filled_timeline),
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_views.py::test_analytics_view_has_monthly_timeline -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_views.py jobs/views.py
git commit -m "feat: add monthly timeline data to analytics"
```

---

## Task 5: Add velocity trend data to view

**Files:**
- Modify: `jobs/views.py` (analytics view)
- Test: `tests/test_views.py`

**Step 1: Write the failing test**

```python
def test_analytics_view_has_velocity_trend(client, user_with_jobs):
    """Test that analytics view returns velocity trend data."""
    client.force_login(user_with_jobs['user'])
    response = client.get('/analytics/')
    assert response.status_code == 200
    context = response.context
    assert 'velocity_json' in context
    velocity = json.loads(context['velocity_json'])
    assert isinstance(velocity, list)
    if velocity:
        assert 'date' in velocity[0]
        assert 'rolling_7d' in velocity[0]
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_views.py::test_analytics_view_has_velocity_trend -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `jobs/views.py` analytics view, add:

```python
# Velocity trend (rolling 7-day average over last 60 days)
velocity_start = now - timedelta(days=60)
daily_counts = list(
    user_jobs.filter(
        Q(applied_at__gte=velocity_start) | Q(created_at__gte=velocity_start)
    )
    .annotate(date=TruncDate('applied_at'))
    .values('date')
    .annotate(count=Count('id'))
)
date_count_map = {item['date']: item['count'] for item in daily_counts if item['date']}

velocity = []
current = velocity_start.date()
window = []
while current <= now.date():
    window.append(date_count_map.get(current, 0))
    if len(window) > 7:
        window.pop(0)
    velocity.append({
        'date': current.isoformat(),
        'rolling_7d': sum(window) / len(window)
    })
    current += timedelta(days=1)
```

Add to context:
```python
"velocity_json": json.dumps(velocity),
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_views.py::test_analytics_view_has_velocity_trend -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_views.py jobs/views.py
git commit -m "feat: add velocity trend data to analytics"
```

---

## Task 6: Add activity heatmap data to view

**Files:**
- Modify: `jobs/views.py` (analytics view)
- Test: `tests/test_views.py`

**Step 1: Write the failing test**

```python
def test_analytics_view_has_activity_heatmap(client, user_with_jobs):
    """Test that analytics view returns activity heatmap data."""
    client.force_login(user_with_jobs['user'])
    response = client.get('/analytics/')
    assert response.status_code == 200
    context = response.context
    assert 'heatmap_json' in context
    heatmap = json.loads(context['heatmap_json'])
    assert isinstance(heatmap, list)
    # Should have 7 days × 24 hours = 168 cells
    assert len(heatmap) == 168
    assert 'day' in heatmap[0]
    assert 'hour' in heatmap[0]
    assert 'count' in heatmap[0]
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_views.py::test_analytics_view_has_activity_heatmap -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `jobs/views.py` analytics view, add:

```python
# Activity heatmap (day of week × hour of day)
from django.db.models.functions import ExtractWeekDay, ExtractHour

heatmap_data = list(
    user_jobs.filter(applied_at__isnull=False)
    .annotate(
        day=ExtractWeekDay('applied_at'),
        hour=ExtractHour('applied_at')
    )
    .values('day', 'hour')
    .annotate(count=Count('id'))
)

# Build 7×24 grid (day 1=Sunday in Django)
heatmap = []
for day in range(1, 8):  # 1-7
    for hour in range(24):
        count = next(
            (item['count'] for item in heatmap_data if item['day'] == day and item['hour'] == hour),
            0
        )
        heatmap.append({
            'day': day,
            'day_name': ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][day-1],
            'hour': hour,
            'count': count
        })
```

Add to context:
```python
"heatmap_json": json.dumps(heatmap),
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_views.py::test_analytics_view_has_activity_heatmap -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_views.py jobs/views.py
git commit -m "feat: add activity heatmap data to analytics"
```

---

## Task 7: Update template with summary cards and filter bar

**Files:**
- Modify: `templates/analytics/dashboard.html`
- Test: Manual browser verification

**Step 1: Add new summary cards**

After existing stats div (line 23), add:

```html
<div class="stats timeframe-stats">
    <div class="stat">
        <div class="stat-label">TODAY</div>
        <div class="stat-value">{{ today_count }}</div>
    </div>
    <div class="stat">
        <div class="stat-label">THIS WEEK</div>
        <div class="stat-value">{{ week_count }}</div>
    </div>
    <div class="stat">
        <div class="stat-label">THIS MONTH</div>
        <div class="stat-value">{{ month_count }}</div>
    </div>
</div>
```

**Step 2: Add filter bar**

After the new stats div, add:

```html
<div class="filter-bar">
    <span class="filter-label">Show charts:</span>
    <label class="toggle">
        <input type="checkbox" data-chart="weekly" checked>
        <span>Weekly</span>
    </label>
    <label class="toggle">
        <input type="checkbox" data-chart="timeline">
        <span>Timeline</span>
    </label>
    <label class="toggle">
        <input type="checkbox" data-chart="source" checked>
        <span>By Source</span>
    </label>
    <label class="toggle">
        <input type="checkbox" data-chart="pipeline">
        <span>Pipeline</span>
    </label>
    <label class="toggle">
        <input type="checkbox" data-chart="response">
        <span>Response Time</span>
    </label>
    <label class="toggle">
        <input type="checkbox" data-chart="heatmap">
        <span>Heatmap</span>
    </label>
    <label class="toggle">
        <input type="checkbox" data-chart="velocity">
        <span>Velocity</span>
    </label>
</div>
```

**Step 3: Wrap each chart in conditional container**

Wrap weekly chart (lines 26-34):
```html
<div class="chart-section" data-chart-section="weekly">
    <div class="chart-container">
        <h3>APPLICATIONS / WEEK</h3>
        <canvas id="weeklyChart"></canvas>
    </div>
</div>
```

Wrap source chart similarly.

Add new sections:
```html
<div class="chart-section" data-chart-section="timeline" style="display: none;">
    <div class="chart-container">
        <h3>APPLICATIONS TIMELINE</h3>
        <canvas id="timelineChart"></canvas>
    </div>
</div>

<div class="chart-section" data-chart-section="pipeline" style="display: none;">
    <div class="chart-container">
        <h3>PIPELINE STATUS</h3>
        <canvas id="pipelineChart"></canvas>
    </div>
</div>

<div class="chart-section" data-chart-section="response" style="display: none;">
    <div class="chart-container">
        <h3>RESPONSE TIMES</h3>
        <div class="response-stats">
            <div class="response-stat">
                <span class="value" id="appliedToResponse">-</span>
                <span class="label">days to first response</span>
            </div>
            <div class="response-stat">
                <span class="value" id="appliedToInterview">-</span>
                <span class="label">days to interview</span>
            </div>
            <div class="response-stat">
                <span class="value" id="interviewToOffer">-</span>
                <span class="label">days to offer</span>
            </div>
        </div>
    </div>
</div>

<div class="chart-section" data-chart-section="heatmap" style="display: none;">
    <div class="chart-container">
        <h3>APPLICATION ACTIVITY</h3>
        <div class="heatmap-grid" id="heatmapGrid"></div>
    </div>
</div>

<div class="chart-section" data-chart-section="velocity" style="display: none;">
    <div class="chart-container">
        <h3>APPLICATION VELOCITY</h3>
        <canvas id="velocityChart"></canvas>
    </div>
</div>
```

**Step 4: Add JavaScript for toggles and new charts**

After existing script (line 85), add:

```javascript
// Parse new data
var timelineData = {{ timeline_json|safe }};
var pipelineData = {{ pipeline_json|safe }};
var responseTimes = {{ response_times_json|safe }};
var heatmapData = {{ heatmap_json|safe }};
var velocityData = {{ velocity_json|safe }};

// Toggle functionality with localStorage
document.querySelectorAll('.filter-bar input[type="checkbox"]').forEach(function(toggle) {
    var chart = toggle.dataset.chart;
    var section = document.querySelector('[data-chart-section="' + chart + '"]');
    
    // Load saved state
    var saved = localStorage.getItem('chart_' + chart);
    if (saved !== null) {
        toggle.checked = saved === 'true';
        if (section) section.style.display = toggle.checked ? 'block' : 'none';
    }
    
    // Save on change
    toggle.addEventListener('change', function() {
        localStorage.setItem('chart_' + chart, toggle.checked);
        if (section) section.style.display = toggle.checked ? 'block' : 'none';
    });
});

// Timeline chart
if (timelineData.length > 0) {
    new Chart(document.getElementById('timelineChart'), {
        type: 'line',
        data: {
            labels: timelineData.map(function(d) { return d.date; }),
            datasets: [{
                label: 'Applications',
                data: timelineData.map(function(d) { return d.count; }),
                borderColor: '#fff',
                backgroundColor: 'rgba(255,255,255,0.1)',
                fill: true,
                tension: 0.3
            }]
        },
        options: {
            plugins: { legend: { display: false } },
            scales: {
                x: { grid: { display: false } },
                y: { grid: { display: false }, ticks: { stepSize: 1 }, beginAtZero: true }
            }
        }
    });
}

// Pipeline chart
if (pipelineData.length > 0) {
    new Chart(document.getElementById('pipelineChart'), {
        type: 'bar',
        data: {
            labels: pipelineData.map(function(d) { return d.label; }),
            datasets: [{
                data: pipelineData.map(function(d) { return d.count; }),
                backgroundColor: '#aaa',
            }]
        },
        options: {
            indexAxis: 'y',
            plugins: { legend: { display: false } },
            scales: {
                x: { grid: { display: false }, ticks: { stepSize: 1 } },
                y: { grid: { display: false } }
            }
        }
    });
}

// Response times
if (responseTimes.applied_to_response_avg > 0) {
    document.getElementById('appliedToResponse').textContent = 
        responseTimes.applied_to_response_avg.toFixed(1);
}
if (responseTimes.applied_to_interview_avg > 0) {
    document.getElementById('appliedToInterview').textContent = 
        responseTimes.applied_to_interview_avg.toFixed(1);
}
if (responseTimes.interview_to_offer_avg > 0) {
    document.getElementById('interviewToOffer').textContent = 
        responseTimes.interview_to_offer_avg.toFixed(1);
}

// Velocity chart
if (velocityData.length > 0) {
    new Chart(document.getElementById('velocityChart'), {
        type: 'line',
        data: {
            labels: velocityData.map(function(d) { return d.date; }),
            datasets: [{
                label: '7-day avg',
                data: velocityData.map(function(d) { return d.rolling_7d; }),
                borderColor: '#fff',
                backgroundColor: 'transparent',
                tension: 0.3
            }]
        },
        options: {
            plugins: { legend: { display: false } },
            scales: {
                x: { grid: { display: false } },
                y: { grid: { display: false }, beginAtZero: true }
            }
        }
    });
}

// Heatmap grid
var heatmapGrid = document.getElementById('heatmapGrid');
if (heatmapGrid && heatmapData.length > 0) {
    var maxCount = Math.max.apply(Math, heatmapData.map(function(d) { return d.count; }));
    var days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    
    // Create grid
    heatmapData.forEach(function(cell) {
        var div = document.createElement('div');
        div.className = 'heatmap-cell';
        div.style.opacity = maxCount > 0 ? (cell.count / maxCount * 0.8 + 0.2) : 0.2;
        div.title = cell.day_name + ' ' + cell.hour + ':00 - ' + cell.count + ' applications';
        heatmapGrid.appendChild(div);
    });
}
```

**Step 5: Commit**

```bash
git add templates/analytics/dashboard.html
git commit -m "feat: add summary cards, filter bar, and new chart sections to analytics template"
```

---

## Task 8: Add CSS for filter bar and heatmap

**Files:**
- Modify: `static/css/style.css` (or create `static/css/dashboard.css`)
- Test: Visual verification in browser

**Step 1: Add filter bar styles**

```css
.filter-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    align-items: center;
    padding: 1rem;
    margin: 1rem 0;
    border: 1px solid var(--border, #333);
}

.filter-label {
    font-size: 0.75rem;
    text-transform: uppercase;
    color: var(--muted, #888);
    margin-right: 0.5rem;
}

.filter-bar .toggle {
    display: flex;
    align-items: center;
    gap: 0.25rem;
    cursor: pointer;
    font-size: 0.875rem;
}

.filter-bar .toggle input {
    accent-color: #fff;
}
```

**Step 2: Add chart section styles**

```css
.chart-section {
    margin-bottom: 2rem;
}

.response-stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 1rem;
    padding: 1rem;
}

.response-stat {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 1rem;
    border: 1px solid var(--border, #333);
}

.response-stat .value {
    font-size: 2rem;
    font-weight: bold;
}

.response-stat .label {
    font-size: 0.75rem;
    text-transform: uppercase;
    color: var(--muted, #888);
    text-align: center;
}
```

**Step 3: Add heatmap grid styles**

```css
.heatmap-grid {
    display: grid;
    grid-template-columns: repeat(24, 1fr);
    gap: 2px;
    padding: 1rem;
}

.heatmap-cell {
    aspect-ratio: 1;
    background: #fff;
    min-width: 8px;
}
```

**Step 4: Commit**

```bash
git add static/css/
git commit -m "style: add CSS for analytics filter bar and heatmap"
```

---

## Task 9: Run full test suite

**Step 1: Run all analytics-related tests**

```bash
pytest tests/test_views.py -v -k analytics
```

Expected: All 7 new tests pass

**Step 2: Run full test suite**

```bash
pytest tests/ -v
```

Expected: All tests pass (or pre-existing failures noted)

**Step 3: Manual browser test**

1. Run dev server: `python manage.py runserver`
2. Visit `/analytics/`
3. Verify:
   - Today/Week/Month cards show correct counts
   - Weekly chart renders
   - Toggle switches work
   - localStorage persists toggle state
   - Timeline, Pipeline, Response Time, Heatmap, Velocity sections render when toggled

**Step 4: Commit any fixes**

```bash
git add .
git commit -m "fix: final tweaks from testing"
```

---

## Summary of Changes

| File | What Changed |
|------|--------------|
| `jobs/views.py` | Added today/week/month counts, pipeline breakdown, response times, monthly timeline, velocity trend, activity heatmap aggregations |
| `templates/analytics/dashboard.html` | Added summary cards, filter bar with toggles, new chart sections with Chart.js instances |
| `static/css/style.css` (or new file) | Added styles for filter bar, response stats, heatmap grid |
| `tests/test_views.py` | Added 7 new tests for analytics view data |

---

## Post-Implementation Notes

- Response time calculations are simplified (return 0 for now). To implement fully, need to parse Activity descriptions and calculate date deltas between status transitions.
- Heatmap uses 7×24 CSS grid. Days are 0-6 (Sun-Sat), hours are 0-23.
- Toggle state persists via localStorage keys: `chart_weekly`, `chart_timeline`, etc.
