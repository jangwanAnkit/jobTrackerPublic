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
            response = self._authenticate_cloudflare(request)
            if response is not None:
                return response

        return self.get_response(request)

    def _authenticate_debug(self, request):
        """Auto-authenticate as the first user in DEBUG mode.

        Sets request.user and the session without calling django_login(),
        because django_login() rotates the CSRF token on every request,
        which breaks HTMX POST requests (the token rotates between the
        page render and the subsequent AJAX request).
        """
        User = get_user_model()
        user = User.objects.first()
        if user:
            request.user = user
            from django.contrib.auth import (
                BACKEND_SESSION_KEY,
                HASH_SESSION_KEY,
                SESSION_KEY,
            )

            session_auth_hash = ""
            if hasattr(user, "get_session_auth_hash"):
                session_auth_hash = user.get_session_auth_hash()

            if SESSION_KEY in request.session:
                if request.session[SESSION_KEY] != str(user.pk):
                    request.session.cycle_key()
                    request.session[SESSION_KEY] = str(user.pk)
                    request.session[BACKEND_SESSION_KEY] = (
                        "django.contrib.auth.backends.ModelBackend"
                    )
                    request.session[HASH_SESSION_KEY] = session_auth_hash
            else:
                request.session[SESSION_KEY] = str(user.pk)
                request.session[BACKEND_SESSION_KEY] = (
                    "django.contrib.auth.backends.ModelBackend"
                )
                request.session[HASH_SESSION_KEY] = session_auth_hash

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
