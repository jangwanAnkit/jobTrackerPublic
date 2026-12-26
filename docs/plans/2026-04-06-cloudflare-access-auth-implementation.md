# Cloudflare Access JWT Auth Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Bypass django-allauth login flow by trusting Cloudflare Access JWT headers, while keeping allauth intact as a dormant fallback.

**Architecture:** A new Django middleware (`CloudflareAuthMiddleware`) intercepts every request. In DEBUG mode, it auto-authenticates as the first user. In production, it verifies the `Cf-Access-Jwt-Assertion` header cryptographically against Cloudflare's public keys and resolves the Django user by email. Existing `@login_required` decorators and `IsAuthenticated` permissions work unchanged because the middleware sets `request.user`.

**Tech Stack:** Django 6.0, PyJWT, cryptography, requests, django-allauth (dormant)

---

### Task 1: Create `jobs/cloudflare_auth.py` — JWT verification module

**Files:**
- Create: `jobs/cloudflare_auth.py`

**Step 1: Write the failing test**

```python
# tests/test_cloudflare_auth.py
import pytest
from unittest.mock import patch, MagicMock
from jobs.cloudflare_auth import verify_cloudflare_jwt, get_public_keys, _cached_keys

def test_verify_cloudflare_jwt_missing_header():
    """Should raise when Cf-Access-Jwt-Assertion header is missing."""
    request = MagicMock()
    request.headers.get.return_value = None
    with pytest.raises(Exception, match="Missing Cloudflare JWT"):
        verify_cloudflare_jwt(request)
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cloudflare_auth.py::test_verify_cloudflare_jwt_missing_header -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'jobs.cloudflare_auth'"

**Step 3: Write minimal implementation**

```python
# jobs/cloudflare_auth.py
import logging
import jwt
import requests
from jwt.algorithms import RSAAlgorithm

logger = logging.getLogger(__name__)

# Cloudflare Zero Trust config
CF_TEAM_DOMAIN = "https://your-team.cloudflareaccess.com"
CF_AUDIENCE = "your-cloudflare-audience-tag"
CF_CERTS_URL = f"{CF_TEAM_DOMAIN}/cdn-cgi/access/certs"

# In-memory cache for public keys (keyed by kid)
_cached_keys = {}


def get_public_keys():
    """Fetch Cloudflare JWKS and convert to RSA public key objects. Results are cached."""
    global _cached_keys
    if not _cached_keys:
        response = requests.get(CF_CERTS_URL)
        response.raise_for_status()
        jwks = response.json()["keys"]
        for jwk in jwks:
            _cached_keys[jwk["kid"]] = RSAAlgorithm.from_jwk(jwk)
        logger.info("cloudflare_auth: fetched %d public keys", len(_cached_keys))
    return _cached_keys


def verify_cloudflare_jwt(request):
    """Verify Cloudflare Access JWT from request header. Returns verified email."""
    token = request.headers.get("Cf-Access-Jwt-Assertion")
    if not token:
        raise Exception("Missing Cloudflare JWT")

    try:
        unverified_header = jwt.get_unverified_header(token)
        kid = unverified_header.get("kid")

        public_keys = get_public_keys()
        public_key = public_keys.get(kid)

        if not public_key:
            # Key rotation: clear cache and retry
            global _cached_keys
            _cached_keys = {}
            public_keys = get_public_keys()
            public_key = public_keys.get(kid)
            if not public_key:
                raise Exception("Public key not found")

        decoded_payload = jwt.decode(
            token,
            key=public_key,
            algorithms=["RS256"],
            audience=CF_AUDIENCE,
            issuer=CF_TEAM_DOMAIN,
        )

        email = decoded_payload.get("email")
        if not email:
            raise Exception("No email in token payload")

        return email

    except jwt.ExpiredSignatureError:
        raise Exception("Token has expired")
    except jwt.InvalidTokenError as e:
        raise Exception(f"Invalid token: {str(e)}")
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_cloudflare_auth.py::test_verify_cloudflare_jwt_missing_header -v`
Expected: PASS

**Step 5: Commit**

```bash
git add jobs/cloudflare_auth.py tests/test_cloudflare_auth.py
git commit -m "feat: add Cloudflare JWT verification module"
```

---

### Task 2: Write tests for `get_public_keys` caching behavior

**Files:**
- Modify: `tests/test_cloudflare_auth.py`

**Step 1: Write the failing test**

Add to `tests/test_cloudflare_auth.py`:

```python
@patch("jobs.cloudflare_auth.requests.get")
def test_get_public_keys_caches_result(mock_get):
    """Public keys should be fetched only once and cached."""
    from jobs.cloudflare_auth import get_public_keys, _cached_keys
    # Reset cache for this test
    import jobs.cloudflare_auth as cf_auth
    cf_auth._cached_keys = {}

    mock_response = MagicMock()
    mock_response.json.return_value = {
        "keys": [{"kid": "key1", "kty": "RSA", "n": "test", "e": "AQAB"}]
    }
    mock_response.raise_for_status = MagicMock()
    mock_get.return_value = mock_response

    with patch("jwt.algorithms.RSAAlgorithm.from_jwk", return_value="mock_key"):
        get_public_keys()
        get_public_keys()  # Second call should use cache

    assert mock_get.call_count == 1
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cloudflare_auth.py::test_get_public_keys_caches_result -v`
Expected: FAIL (cache logic not yet tested, but implementation from Task 1 already has caching — this test validates it)

**Step 3: No code change needed** — caching is already in Task 1's implementation. This is a verification test.

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_cloudflare_auth.py::test_get_public_keys_caches_result -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_cloudflare_auth.py
git commit -m "test: add Cloudflare auth key caching test"
```

---

### Task 3: Add `CloudflareAuthMiddleware` to `jobs/middleware.py`

**Files:**
- Modify: `jobs/middleware.py`

**Step 1: Write the failing test**

Add to `tests/test_cloudflare_auth.py`:

```python
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from jobs.middleware import CloudflareAuthMiddleware

User = get_user_model()

def test_cloudflare_middleware_debug_mode_auto_authenticates(settings):
    """In DEBUG mode, middleware should authenticate as first user."""
    settings.DEBUG = True
    User.objects.create_user(username="testuser", email="test@example.com")

    factory = RequestFactory()
    request = factory.get("/")
    request.user = None  # Simulate unauthenticated

    def dummy_get_response(req):
        from django.http import HttpResponse
        return HttpResponse("ok")

    middleware = CloudflareAuthMiddleware(dummy_get_response)
    middleware(request)

    assert request.user.is_authenticated
    assert request.user.email == "test@example.com"
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cloudflare_auth.py::test_cloudflare_middleware_debug_mode_auto_authenticates -v`
Expected: FAIL with "ImportError: cannot import name 'CloudflareAuthMiddleware'"

**Step 3: Write minimal implementation**

Add to the end of `jobs/middleware.py`:

```python
import logging
import time

from django.contrib.auth import get_user_model
from django.contrib.auth import login as django_login
from django.http import HttpResponseForbidden

logger = logging.getLogger("jobs.middleware")

# Paths to skip logging (static files, etc.)
SKIP_PATHS = ("/static/", "/favicon.ico")


class RequestLoggingMiddleware:
    """Log every HTTP request with method, path, status, and response time."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Skip static files
        if any(request.path.startswith(p) for p in SKIP_PATHS):
            return self.get_response(request)

        start = time.monotonic()
        response = self.get_response(request)
        duration_ms = (time.monotonic() - start) * 1000

        user = getattr(request, "user", None)
        user_str = str(user) if user and user.is_authenticated else "anon"

        log_msg = (
            f"{request.method} {request.path} "
            f"{response.status_code} {duration_ms:.0f}ms "
            f"user={user_str}"
        )

        if response.status_code >= 500:
            logger.error(log_msg)
        elif response.status_code >= 400:
            logger.warning(log_msg)
        else:
            logger.info(log_msg)

        return response


class CloudflareAuthMiddleware:
    """Authenticate users via Cloudflare Access JWT or auto-auth in DEBUG mode.

    In DEBUG mode: auto-authenticates as the first user in the database.
    In production: verifies Cf-Access-Jwt-Assertion header and resolves user by email.
    Falls through to allauth session auth if neither applies.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings

        if settings.DEBUG:
            self._authenticate_debug(request)
        else:
            self._authenticate_cloudflare(request)

        return self.get_response(request)

    def _authenticate_debug(self, request):
        """Auto-authenticate as the first user in DEBUG mode."""
        User = get_user_model()
        user = User.objects.first()
        if user:
            request.user = user
            django_login(request, user, backend="django.contrib.auth.backends.ModelBackend")

    def _authenticate_cloudflare(self, request):
        """Verify Cloudflare JWT and authenticate user."""
        from .cloudflare_auth import verify_cloudflare_jwt

        User = get_user_model()
        token = request.headers.get("Cf-Access-Jwt-Assertion")

        if not token:
            return  # No token — let allauth session or @login_required handle it

        try:
            email = verify_cloudflare_jwt(request)
        except Exception as e:
            logger.warning("cloudflare_auth: JWT verification failed: %s", e)
            return HttpResponseForbidden("Unauthorized")

        # Resolve or create user by email
        user, created = User.objects.get_or_create(
            email=email,
            defaults={"username": email.split("@")[0]},
        )
        if created:
            logger.info("cloudflare_auth: created user for email=%s", email)

        request.user = user
        django_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_cloudflare_auth.py::test_cloudflare_middleware_debug_mode_auto_authenticates -v`
Expected: PASS

**Step 5: Commit**

```bash
git add jobs/middleware.py tests/test_cloudflare_auth.py
git commit -m "feat: add CloudflareAuthMiddleware with DEBUG bypass"
```

---

### Task 4: Register middleware and add Cloudflare settings in `config/settings.py`

**Files:**
- Modify: `config/settings.py`

**Step 1: Add Cloudflare settings and middleware registration**

Add after the `TELEGRAM_USER_EMAIL` line (around line 189):

```python
# Cloudflare Access JWT auth
CF_TEAM_DOMAIN = os.getenv("CF_TEAM_DOMAIN", "https://your-team.cloudflareaccess.com")
CF_AUDIENCE = os.getenv("CF_AUDIENCE", "your-cloudflare-audience-tag")
```

Insert `CloudflareAuthMiddleware` into `MIDDLEWARE` list, **before** `AuthenticationMiddleware`:

```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "jobs.middleware.CloudflareAuthMiddleware",  # <-- NEW: must be before AuthenticationMiddleware
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "jobs.middleware.RequestLoggingMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]
```

**Step 2: Verify no syntax errors**

Run: `python -c "import config.settings; print('OK')"`
Expected: `OK`

**Step 3: Verify Django checks pass**

Run: `python manage.py check`
Expected: `System check identified no issues (0 silenced).`

**Step 4: Commit**

```bash
git add config/settings.py
git commit -m "config: register CloudflareAuthMiddleware and add CF settings"
```

---

### Task 5: End-to-end test — verify local dev auto-auth works

**Files:**
- No file changes

**Step 1: Ensure at least one user exists in DB**

Run: `python manage.py shell -c "from django.contrib.auth.models import User; print(User.objects.count())"`
Expected: `1` (or more)

**Step 2: Start dev server and hit a protected route**

Run: `python manage.py runserver`
Then in another terminal: `curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/`
Expected: `200` (not `302` redirect to `/accounts/login/`)

**Step 3: Verify API endpoint also works**

Run: `curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/api/jobs/`
Expected: `200` (not `403`)

**Step 4: Commit (no code changes, just verification)**

---

### Task 6: Add `requests` to explicit dependencies in `pyproject.toml`

**Files:**
- Modify: `pyproject.toml`

**Step 1: Add `requests` as a direct dependency**

Find the dependencies section and add `requests` if not already present:

```toml
dependencies = [
    ...
    "requests>=2.31.0",
    ...
]
```

**Step 2: Verify dependency resolves**

Run: `pip install -e .`
Expected: Success, no conflicts

**Step 3: Commit**

```bash
git add pyproject.toml
git commit -m "deps: add requests as explicit dependency for Cloudflare auth"
```

---

### Task 7: Add `CF_TEAM_DOMAIN` and `CF_AUDIENCE` to `.env.example`

**Files:**
- Modify: `.env.example`

**Step 1: Add Cloudflare env vars**

Append to `.env.example`:

```
# Cloudflare Access (production auth)
CF_TEAM_DOMAIN=https://your-team.cloudflareaccess.com
CF_AUDIENCE=your-cloudflare-audience-tag
```

**Step 2: Commit**

```bash
git add .env.example
git commit -m "docs: add Cloudflare Access env vars to .env.example"
```
