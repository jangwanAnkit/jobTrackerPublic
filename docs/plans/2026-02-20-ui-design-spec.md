# JobTracker UI Design Spec

## Aesthetic Direction

**Tone:** Terminal-utilitarian. Feels like a developer's personal tool, not a SaaS product. Think `htop` meets a spreadsheet.

**Principles:**
- Black background, white text. No grays except for borders/muted text.
- JetBrains Mono everywhere. One font, one weight (400), bold (700) for emphasis only.
- No animations. No transitions. No hover color changes. Instant.
- No rounded corners. No shadows. No gradients. No icons (use text labels).
- No CSS framework. One small CSS file. Under 200 lines.
- Dense information display. No wasted space.
- Borders for structure, not color.

---

## Color Palette

```css
:root {
  --bg: #000;
  --fg: #fff;
  --muted: #888;
  --border: #333;
  --accent: #fff;           /* same as fg — no accent color */
  --status-saved: #888;
  --status-applied: #fff;
  --status-assessment: #fff;
  --status-interview: #fff;
  --status-offer: #0f0;     /* green — the only color, signals success */
  --status-rejected: #f00;  /* red — signals failure */
  --status-ghosted: #555;
  --status-archived: #333;
}
```

Only two non-monochrome colors: green for offers, red for rejections. Everything else is white/gray/black.

---

## Typography

```css
body {
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
}
```

- Load JetBrains Mono via Google Fonts CDN (single weight: 400 + 700)
- `13px` base — dense, readable on desktop
- `tabular-nums` for all numbers (dates, counts, stats)
- No letter-spacing changes
- `text-transform: uppercase` for status badges and nav labels

---

## Layout

```
┌──────────────────────────────────────────────────────┐
│ JOBTRACKER    KANBAN  LIST  ANALYTICS  +ADD    LOGOUT│
├──────────────────────────────────────────────────────┤
│                                                      │
│  [page content]                                      │
│                                                      │
└──────────────────────────────────────────────────────┘
```

- Full-width, no max-width container. Use the whole screen.
- Nav is a single line, items separated by spaces. Active link is underlined.
- `1rem` padding on body. No more.
- No sidebar. No footer.

---

## Components

### Nav Bar

```
JOBTRACKER    KANBAN  LIST  ANALYTICS  +ADD         LOGOUT
```

- All caps, spaced with `gap: 2rem`
- "JOBTRACKER" is bold, left-aligned
- Links are plain white, no underline. Active = underline.
- `border-bottom: 1px solid var(--border)` separates nav from content
- `padding: 0.5rem 1rem`

### Status Badge

```css
.status {
  text-transform: uppercase;
  font-size: 11px;
  padding: 2px 6px;
  border: 1px solid currentColor;
  display: inline-block;
}
```

- No background fill. Just a border + text in the status color.
- Small, inline, unobtrusive.

### Job Card (Kanban)

```
┌─────────────────────────┐
│ Backend Engineer        │
│ Stripe                  │
│ wellfound · 3d ago      │
└─────────────────────────┘
```

- `border: 1px solid var(--border)`
- No background (same as page bg)
- `padding: 0.5rem`
- `margin-bottom: 4px`
- Title is bold. Company is regular. Source + time are `--muted`.
- Click → navigates to detail page

### Kanban Board

```
SAVED        APPLIED      INTERVIEW    OFFER       REJECTED
─────────    ─────────    ─────────    ─────────   ─────────
[card]       [card]       [card]       [card]      [card]
[card]       [card]                                [card]
[card]
```

- CSS Grid: `grid-template-columns: repeat(auto-fit, minmax(200px, 1fr))`
- Column headers are uppercase, `--muted` color, `border-bottom: 1px solid var(--border)`
- Drag-drop via SortableJS (CDN). Minimal — just move cards between columns.
- No visual drag feedback beyond browser default.

### Job List (Table)

```
TITLE              COMPANY     STATUS     SOURCE      PRIORITY   APPLIED
───────────────────────────────────────────────────────────────────────────
Backend Engineer   Stripe      APPLIED    wellfound   ███░░      Feb 15
SDE II             Google      INTERVIEW  linkedin    █████      Feb 10
Frontend Dev       Razorpay    SAVED      instahyre   ██░░░      —
```

- Plain `<table>` with `border-collapse: collapse`
- `border-bottom: 1px solid var(--border)` on rows
- Headers: uppercase, `--muted`, left-aligned
- Priority: rendered as `█` blocks (1-5), not numbers
- Clickable rows → detail page
- Filter bar above table: dropdowns for status/source, text input for search
- Filters use `<select>` and `<input>` with minimal styling (border, bg transparent, white text)

### Job Detail

```
← BACK

BACKEND ENGINEER @ STRIPE
STATUS: APPLIED    SOURCE: wellfound    PRIORITY: ███░░

Location:     Remote
Salary:       —
Applied:      Feb 15, 2026
Last activity: 3 days ago
URL:          https://wellfound.com/...

NOTES
─────────────────────────────────────
Recruiter seemed interested. Follow up next week.

[                                    ]
[         add note...                ]
[____________________________________]  [SUBMIT]

ACTIVITY
─────────────────────────────────────
Feb 15  STATUS_CHANGE  Job created with status: applied
Feb 15  EMAIL          Created from email: Your application to...
Feb 18  NOTE           Recruiter seemed interested.
```

- Title is large (18px), bold, uppercase
- Metadata as `label: value` pairs, single column
- Notes section with a plain `<textarea>` and SUBMIT button
- Activity timeline: simple list, date + type + description
- [EDIT] link at top right

### Analytics

```
APPLICATIONS: 47    RESPONSE RATE: 23.4%    INTERVIEWS: 8    GHOST RATE: 41%

APPLICATIONS / WEEK
─────────────────────────────────────
Feb 03  ████████████  12
Feb 10  ████████  8
Feb 17  ██████████████████  18

BY SOURCE
─────────────────────────────────────
wellfound   ████████████████  22
linkedin    ██████████  14
instahyre   ████  6
email       ███  5
```

- Stat cards at top: just numbers, no boxes. Large font (20px) for the number, small label above.
- Charts: use Chart.js but with monochrome config:
  - Bar chart: white bars, no grid lines, black background
  - Doughnut/pie: shades of white/gray, no legends (labels inline)
  - Chart.js config: `plugins.legend.display: false`, minimal ticks

```js
// Chart.js monochrome config
Chart.defaults.color = '#888';
Chart.defaults.borderColor = '#333';
Chart.defaults.font.family = "'JetBrains Mono', monospace";
Chart.defaults.font.size = 11;
```

### Forms (Add/Edit Job)

```
TITLE     [________________________]
COMPANY   [________________________]
LOCATION  [________________________]
SOURCE    [wellfound           ▼]
STATUS    [saved               ▼]
PRIORITY  [3                   ▼]
URL       [________________________]
NOTES     [                        ]
          [________________________]

                          [SAVE JOB]
```

- Labels left-aligned, inputs right. Or labels above inputs on narrow screens.
- Inputs: `background: transparent`, `border: 1px solid var(--border)`, `color: var(--fg)`
- Focus state: `border-color: var(--fg)` — just brightens the border
- Submit button: `border: 1px solid var(--fg)`, `background: var(--fg)`, `color: var(--bg)` — inverted
- No placeholders. Labels are enough.

### Login

```


            JOBTRACKER
            ──────────

            USERNAME  [____________]
            PASSWORD  [____________]

                         [LOGIN]


```

- Centered vertically and horizontally
- Same input styling as forms
- No decoration, no logo, no tagline

---

## Responsive

- Desktop-first. This is a personal tool used on your laptop.
- Below 768px: Kanban columns stack vertically. Table becomes card list.
- No hamburger menu. Nav wraps naturally.

---

## File Structure

```
static/
  css/
    style.css          # single file, under 200 lines
```

No build step. No preprocessor. No CSS variables beyond the palette.

---

## External Dependencies (CDN only)

```html
<!-- JetBrains Mono -->
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">

<!-- HTMX -->
<script src="https://unpkg.com/htmx.org@2.0.4"></script>

<!-- Chart.js -->
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>

<!-- SortableJS (for kanban drag-drop) -->
<script src="https://cdn.jsdelivr.net/npm/sortablejs@1.15.6/Sortable.min.js"></script>
```

No other dependencies. Total external load: ~4 files.
