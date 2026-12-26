# CLI Bot REPL Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a Django management command `bot_cli` that provides an interactive REPL for testing the Telegram bot's AI functionality without requiring Telegram integration.

**Architecture:** Create a management command that uses the existing `_route_freeform_message()` function from `telegram_views.py`, but instead of sending Telegram replies, prints responses to the console. The AI layer (`telegram_ai.py`) is already platform-agnostic.

**Tech Stack:** Django management commands, cmd module for REPL, existing services.py

---

### Task 1: Create bot_cli management command

**Files:**
- Create: `jobs/management/commands/bot_cli.py`

**Step 1: Create the file**

```python
import cmd
import logging
import sys
from django.contrib.auth import get_user_model
from django.conf import settings
from jobs.telegram_views import _route_freeform_message, _get_telegram_user
from jobs.telegram_ai import _add_to_history, _get_context

logger = logging.getLogger(__name__)
User = get_user_model()


class BotCLI(cmd.Cmd):
    intro = "🤖 Job Tracker CLI (type /help for commands, Ctrl+C to exit)\n"
    prompt = "> "

    def __init__(self):
        super().__init__()
        self.user = _get_telegram_user()
        self.chat_id = "cli_session"
        if self.user:
            self.intro += f"Logged in as: {self.user.email}\n"
        else:
            self.intro += "⚠️ No user found!\n"

    def do_help(self, arg):
        """Show available commands"""
        self.msg("Available commands:")
        self.msg("  /help    - Show this help")
        self.msg("  /whoami  - Show current user")
        self.msg("  /clear   - Clear chat context")
        self.msg("  /exit    - Exit the REPL")
        self.msg("")
        self.msg("You can also type any message to process it through the AI pipeline.")

    def do_whoami(self, arg):
        """Show current user"""
        if self.user:
            self.msg(f"Logged in as: {self.user.email}")
        else:
            self.msg("No user found!")

    def do_clear(self, arg):
        """Clear chat context"""
        from jobs.telegram_ai import _chat_history
        if self.chat_id in _chat_history:
            del _chat_history[self.chat_id]
        self.msg("Chat context cleared.")

    def do_exit(self, arg):
        """Exit the REPL"""
        self.msg("Goodbye!")
        return True

    def do_quit(self, arg):
        """Exit the REPL"""
        return self.do_exit(arg)

    def default(self, line):
        """Process freeform messages"""
        if line.startswith("/"):
            self.msg(f"Unknown command: {line}. Type /help for available commands.")
            return

        if not self.user:
            self.msg("⚠️ No user configured!")
            return

        # Add user message to history
        _add_to_history(self.chat_id, "user", line)

        # Route through the existing function
        # Note: _route_freeform_message returns a string, we print it
        try:
            reply = _route_freeform_message(line, self.user, self.chat_id)
            self.msg(reply)
        except Exception as e:
            logger.error("cli.error error=%s", e)
            self.msg(f"⚠️ Error: {e}")

    def msg(self, text):
        """Print a message (could be enhanced with colors later)"""
        print(text)


class Command(BaseCommand):
    help = "Start an interactive CLI REPL for testing the bot"

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("Starting Job Tracker CLI..."))
        cli = BotCLI()
        cli.cmdloop()
```

**Step 2: Verify file was created**

Run: `ls -la jobs/management/commands/bot_cli.py`

**Step 3: Test the command runs**

Run: `python manage.py bot_cli --help`
Expected: Shows help text

---

### Task 2: Test REPL with sample messages

**Files:**
- Test: Manual testing with `python manage.py bot_cli`

**Step 1: Start the CLI**

Run: `python manage.py bot_cli`
Expected: Shows prompt with user email

**Step 2: Test ADD_JOB intent**

Input: `Applied to SRE at Google`
Expected: `✅ Added: SRE @ Google\nStatus: \`applied\` | Source: \`cli\``

**Step 3: Test ADD_NOTE intent**

Input: `Add note on Google SRE: had phone screen today`
Expected: `📝 Note added to SRE @ Google:\n_had phone screen today_`

**Step 4: Test UPDATE_JOB intent**

Input: `Got rejected from Google`
Expected: `✅ Updated SRE @ Google\nStatus → \`rejected\``

**Step 5: Test QUERY intent**

Input: `Show all my applications`
Expected: Lists jobs

**Step 6: Test UNKNOWN intent**

Input: `Hello random text`
Expected: Help message

---

### Task 3: Verify AI is configured

**Files:**
- Check: `.env` for AI settings

**Step 1: Check AI settings**

Run: `python -c "from django.conf import settings; print('AI_ENABLED:', settings.AI_ENABLED, 'AI_API_KEY:', bool(settings.AI_API_KEY))"`
Expected: Shows if AI is configured

---

### Task 4: Commit

```bash
git add jobs/management/commands/bot_cli.py
git commit -m "feat: add bot_cli management command for local testing"
```
