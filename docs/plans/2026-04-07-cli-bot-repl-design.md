# CLI Bot REPL Design

**Date:** 2026-04-07  
**Status:** Approved

## Overview

Add a Django management command `bot_cli` that provides an interactive REPL for testing the Telegram bot's AI-powered job tracking functionality without requiring Telegram integration.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     bot_cli (REPL)                         │
├─────────────────────────────────────────────────────────────┤
│  • Read user input (interactive)                           │
│  • Route to existing _route_freeform_message()             │
│  • Print responses to console (instead of Telegram)        │
│  • Use in-memory chat context (already exists)             │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│              telegram_views._route_freeform_message         │
├─────────────────────────────────────────────────────────────┤
│  • Classify intent (add_job, add_note, update_job, query)  │
│  • Extract data using AI                                   │
│  • Execute action via services.py                          │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                     services.py                             │
├─────────────────────────────────────────────────────────────┤
│  • upsert_job()                                            │
│  • add_note_to_job()                                       │
│  • update_job_status()                                     │
│  • find_job_fuzzy()                                        │
└─────────────────────────────────────────────────────────────┘
```

## Components

### 1. Management Command
**File:** `jobs/management/commands/bot_cli.py`

- Interactive loop using `python -i` or `cmdloop`-style input
- Prompt: `🤖 Job Tracker CLI (type /help for commands, Ctrl+C to exit)\n> `
- Handle `/help`, `/exit`, and freeform messages
- Print responses with emoji prefix matching Telegram UX

### 2. Output Router
**File:** Modify `telegram_views.py` or create wrapper

- Create `_route_with_output_mode()` that accepts an `output_mode` parameter
- `"telegram"`: use existing `_send_telegram_reply()`
- `"cli"`: print to console with formatting

### 3. User Authentication
- Use existing `_get_telegram_user()` logic
- Falls back to first user in DB
- Show which user is active on startup

## Commands

| Command | Description |
|---------|-------------|
| `/help` | Show available commands |
| `/exit` or `/quit` | Exit the REPL |
| `/whoami` | Show current user |
| `/clear` | Clear chat context |
| Any text | Process as freeform message |

## Responses

| Intent | Response Format |
|--------|----------------|
| ADD_JOB | `✅ Added: {title} @ {company}\nStatus: \`{status}\` \| Source: \`{source}\`` |
| ADD_NOTE | `📝 Note added to *{title} @ {company}*:\n_{note}_` |
| UPDATE_JOB | `✅ Updated *{title} @ {company}*\nStatus → \`{status}\`` |
| QUERY | Return filtered job list |
| LIST_JOBS | Return all jobs |
| UNKNOWN | Help message |

## Implementation Steps

1. Create `jobs/management/commands/bot_cli.py`
2. Refactor `_route_freeform_message()` to accept output mode
3. Add console output routing
4. Test all intent types

## Effort

~2-3 hours for MVP
