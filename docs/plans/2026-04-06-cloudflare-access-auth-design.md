# Cloudflare Access JWT Auth — Design Doc

**Date:** 2026-04-06
**Status:** Approved

## Problem

The app currently uses django-allauth (Google/GitHub OAuth) for authentication. An API gateway (Cloudflare Zero Trust) now sits in front of the app, handling auth at the edge. The app should trust the gateway's JWT instead of managing its own login flow, while keeping allauth intact as a fallback.

## Decision

Replace per-view `@login_required` guards with a single middleware-level auth gate. Allauth remains installed and dormant.

## Architecture

### Components

1. **`jobs/cloudflare_auth.py`** — New module containing:
   - `get_public_keys()` — fetches Cloudflare JWKS, caches in memory (`_cached_keys` dict), handles key rotation (cache miss → refetch → retry)
   - `verify_cloudflare_jwt(request)` — extracts `Cf-Access-Jwt-Assertion` header, decodes with RS256, validates `aud`, `iss`, expiry. Returns verified email.

2. **`jobs/middleware.py`** — Extended with `CloudflareAuthMiddleware`:
   - Runs on every request (placed before `AuthenticationMiddleware`)
   - **If `DEBUG = True`:** auto-resolves to lowest-ID user in DB, sets `request.user` via `login()`
   - **If `DEBUG = False`:** verifies Cloudflare JWT, resolves/creates user by email, sets `request.user`
   - If neither succeeds, lets request pass (existing `@login_required` on views will redirect to allauth login page)

3. **`config/settings.py`** — New settings:
   - `CF_TEAM_DOMAIN = "https://your-team.cloudflareaccess.com"`
   - `CF_AUDIENCE = "your-cloudflare-audience-tag"`
   - Insert `CloudflareAuthMiddleware` into `MIDDLEWARE` list (before `AuthenticationMiddleware`)

### Data Flow

```
Request → CloudflareAuthMiddleware
  ├── DEBUG=True → User.objects.first() → login() → request.user set
  └── DEBUG=False → Cf-Access-Jwt-Assertion header
        ├── Missing → pass (allauth session or @login_required redirect handles it)
        ├── Valid JWT → resolve/create User by email → login() → request.user set
        └── Invalid JWT → HttpResponseForbidden
  ↓
AuthenticationMiddleware (sees user already set, no-op)
  ↓
@login_required views → user is authenticated → proceed
```

### Caching

- **Public keys:** In-memory dict `_cached_keys`, keyed by `kid`. Cleared and refetched only on `kid` miss (key rotation).
- **User lookup:** Not cached. Single-user setup makes this negligible.

### Dependencies

- `PyJWT` — already in `pyproject.toml`
- `cryptography` — already in `pyproject.toml`
- `requests` — already a transitive dependency of Django/allauth

### What stays unchanged

- All `@login_required` decorators on views
- All `IsAuthenticated` on DRF ViewSets
- All `user=request.user` filtering
- All allauth config, templates, URLs
- All OAuth credentials in `.env`

### What changes

- `jobs/middleware.py` — new middleware class
- `jobs/cloudflare_auth.py` — new module
- `config/settings.py` — 2 new settings, 1 new middleware entry

### Local development

`DEBUG = True` → instant access as first user, no OAuth, no JWT. Zero friction.
