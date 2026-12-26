# Google + GitHub Social Login via django-allauth — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add Google and GitHub OAuth login via django-allauth, with signup disabled (single-user app). Login page shows only social buttons; password login preserved as admin-only fallback.

**Architecture:** Install django-allauth 65.x, configure both providers via env vars in settings.py (no admin SocialApp setup). Replace `django.contrib.auth.urls` with `allauth.urls`. Update login template to show only OAuth buttons styled to match existing dark theme.

**Tech Stack:** Django 6.0.2, django-allauth 65.x, UV, Python 3.12, PostgreSQL

---

### Task 1: Install django-allauth

**Files:**
- Modify: `pyproject.toml` (uv will update this)
- Modify: `uv.lock` (auto-updated)

**Step 1: Add the dependency**

Run:
```bash
uv add django-allauth
```
Expected: `pyproject.toml` updated with `django-allauth` in dependencies, `uv.lock` updated.

**Step 2: Verify installation**

Run:
```bash
uv run python -c "import allauth; print(allauth.__version__)"
```
Expected: Prints version 65.x.

**Step 3: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: add django-allauth dependency"
```

---

### Task 2: Update Django settings for allauth

**Files:**
- Modify: `config/settings.py`

**Step 1: Add allauth apps to INSTALLED_APPS**

In `config/settings.py`, add these to `INSTALLED_APPS` after `"django.contrib.staticfiles"`:

```python
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",          # NEW
    "allauth",                       # NEW
    "allauth.account",               # NEW
    "allauth.socialaccount",         # NEW
    "allauth.socialaccount.providers.google",   # NEW
    "allauth.socialaccount.providers.github",   # NEW
    "rest_framework",
    "django_htmx",
    "jobs",
]
```

**Step 2: Add SITE_ID**

Add after `ALLOWED_HOSTS`:

```python
SITE_ID = 1
```

**Step 3: Add AccountMiddleware to MIDDLEWARE**

Add `"allauth.account.middleware.AccountMiddleware"` at the end of `MIDDLEWARE`:

```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "jobs.middleware.RequestLoggingMiddleware",
    "allauth.account.middleware.AccountMiddleware",  # NEW
]
```

**Step 4: Add AUTHENTICATION_BACKENDS**

Add after `SITE_ID`:

```python
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
```

Note: Keep `ModelBackend` so Django admin password login still works.

**Step 5: Add allauth configuration**

Add after `LOGOUT_REDIRECT_URL`:

```python
# allauth config
ACCOUNT_EMAIL_VERIFICATION = "none"
SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_LOGIN_ON_GET = True
SOCIALACCOUNT_ONLY = True

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APP": {
            "client_id": os.getenv("GOOGLE_CLIENT_ID", ""),
            "secret": os.getenv("GOOGLE_CLIENT_SECRET", ""),
        },
        "SCOPE": ["profile", "email"],
    },
    "github": {
        "APP": {
            "client_id": os.getenv("GITHUB_CLIENT_ID", ""),
            "secret": os.getenv("GITHUB_CLIENT_SECRET", ""),
        },
        "SCOPE": ["user:email"],
    },
}
```

`SOCIALACCOUNT_ONLY = True` disables traditional username/password signup/login via allauth — only social login buttons are shown. Django admin password login still works because we kept `ModelBackend` in `AUTHENTICATION_BACKENDS`.

**Step 6: Verify settings load without error**

Run:
```bash
uv run python -c "import django; import os; os.environ['DJANGO_SETTINGS_MODULE']='config.settings'; django.setup(); print('OK')"
```
Expected: `OK`

**Step 7: Commit**

```bash
git add config/settings.py
git commit -m "feat: configure django-allauth settings for Google + GitHub login"
```

---

### Task 3: Update URLs

**Files:**
- Modify: `config/urls.py`

**Step 1: Replace auth URLs with allauth URLs**

Change `config/urls.py` from:

```python
path("accounts/", include("django.contrib.auth.urls")),
```

to:

```python
path("accounts/", include("allauth.urls")),
```

The full file should be:

```python
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path("api/", include("jobs.api_urls")),
    path("accounts/", include("allauth.urls")),
    path("", include("jobs.urls")),
]
```

**Step 2: Verify URL resolution**

Run:
```bash
uv run python manage.py show_urls 2>/dev/null | head -20 || uv run python -c "
import django, os
os.environ['DJANGO_SETTINGS_MODULE']='config.settings'
django.setup()
from django.urls import reverse
print(reverse('account_login'))
print(reverse('socialaccount_signup'))
"
```
Expected: `/accounts/login/` and `/accounts/social/signup/` printed.

**Step 3: Commit**

```bash
git add config/urls.py
git commit -m "feat: wire allauth URLs replacing django.contrib.auth.urls"
```

---

### Task 4: Run migrations

**Step 1: Run migrate**

Run:
```bash
uv run python manage.py migrate
```
Expected: Migrations for `sites`, `account`, `socialaccount` applied successfully.

**Step 2: Verify Site object exists**

Run:
```bash
uv run python manage.py shell -c "
from django.contrib.sites.models import Site
s = Site.objects.get(pk=1)
print(f'Site: {s.domain} / {s.name}')
"
```
Expected: Prints the default site (likely `example.com`). This is fine — allauth uses it internally, and with provider config in settings (not admin), the domain value doesn't matter for OAuth.

**Step 3: Commit**

No files to commit (migrations are from allauth's own package).

---

### Task 5: Update login template

**Files:**
- Modify: `templates/registration/login.html`

**Step 1: Replace username/password form with social login buttons**

Replace the entire content of `templates/registration/login.html` with:

```html
{% load static socialaccount %}
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Login — JobTracker</title>
    <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="{% static 'css/style.css' %}">
</head>
<body>
    <div class="login-container">
        <h1>JOBTRACKER</h1>
        <hr>
        <div class="social-login">
            <a href="{% provider_login_url 'google' %}" class="social-btn">LOGIN WITH GOOGLE</a>
            <a href="{% provider_login_url 'github' %}" class="social-btn">LOGIN WITH GITHUB</a>
        </div>
    </div>
</body>
</html>
```

**Step 2: Add CSS for social login buttons**

In `static/css/style.css`, add after the `.login-container form` block (around line 104):

```css
.social-login {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    width: 200px;
}

.social-btn {
    display: block;
    text-align: center;
    padding: 0.5rem;
    border: 1px solid var(--fg);
    color: var(--fg);
    text-decoration: none;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
}

.social-btn:hover {
    background: var(--fg);
    color: var(--bg);
}
```

**Step 3: Verify template renders**

Run:
```bash
uv run python manage.py runserver
```
Visit `http://localhost:8000/accounts/login/` — should show the two social login buttons styled in the dark theme. (Clicking them will fail until you add real OAuth credentials, which is expected.)

Stop the server with Ctrl+C.

**Step 4: Commit**

```bash
git add templates/registration/login.html static/css/style.css
git commit -m "feat: update login page with Google + GitHub social login buttons"
```

---

### Task 6: Update .env.example

**Files:**
- Modify: `.env.example`

**Step 1: Add OAuth env vars**

Append to `.env.example`:

```
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
```

**Step 2: Commit**

```bash
git add .env.example
git commit -m "docs: add OAuth env vars to .env.example"
```

---

### Task 7: Smoke test the full flow

**Step 1: Start the dev server**

Run:
```bash
uv run python manage.py runserver
```

**Step 2: Manual verification checklist**

- [ ] `http://localhost:8000/` redirects to `/accounts/login/`
- [ ] Login page shows "JOBTRACKER" heading with Google + GitHub buttons
- [ ] No username/password form visible
- [ ] Clicking a social button redirects to the provider (will error without real credentials — that's expected)
- [ ] `http://localhost:8000/admin/` still shows Django admin with password login
- [ ] No console errors or Django warnings

**Step 3: Final commit (if any fixups needed)**

```bash
git add -p  # stage only relevant changes
git commit -m "fix: allauth integration fixups"
```

---

## Post-Implementation: Setting Up OAuth Credentials

Not part of the code tasks, but needed to actually use social login:

### GitHub
1. github.com → Settings → Developer settings → OAuth Apps → New OAuth App
2. Homepage URL: `https://yourdomain.com` (or `http://localhost:8000` for dev)
3. Callback URL: `https://yourdomain.com/accounts/github/login/callback/`
4. Copy Client ID + generate Client Secret → add to `.env`

### Google
1. console.cloud.google.com → New Project → APIs & Services → OAuth consent screen (External) → Credentials → OAuth client ID (Web application)
2. Authorized redirect URI: `https://yourdomain.com/accounts/google/login/callback/`
3. Copy Client ID + Client Secret → add to `.env`
