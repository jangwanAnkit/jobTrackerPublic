import logging

from django.conf import settings

import jwt
import requests
from jwt.algorithms import RSAAlgorithm

logger = logging.getLogger(__name__)

_cached_keys = {}


def _get_cf_config():
    """Return the configured Cloudflare Access team domain and audience tag.

    Reads CF_TEAM_DOMAIN / CF_AUDIENCE from Django settings (which are backed
    by environment variables). Raises if either is missing so a
    misconfigured deployment fails loudly instead of verifying JWTs against
    empty strings.
    """
    team_domain = getattr(settings, "CF_TEAM_DOMAIN", "")
    audience = getattr(settings, "CF_AUDIENCE", "")
    if not team_domain or not audience:
        raise Exception(
            "Cloudflare Access is not configured: set the CF_TEAM_DOMAIN "
            "and CF_AUDIENCE environment variables"
        )
    return team_domain, audience


def get_public_keys():
    """Fetch Cloudflare JWKS and convert to RSA public key objects. Results are cached."""
    global _cached_keys
    if not _cached_keys:
        team_domain, _audience = _get_cf_config()
        certs_url = f"{team_domain}/cdn/cgi/access/certs"
        response = requests.get(certs_url)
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

    team_domain, audience = _get_cf_config()

    try:
        unverified_header = jwt.get_unverified_header(token)
        kid = unverified_header.get("kid")

        public_keys = get_public_keys()
        public_key = public_keys.get(kid)

        if not public_key:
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
            audience=audience,
            issuer=team_domain,
        )

        email = decoded_payload.get("email")
        if not email:
            raise Exception("No email in token payload")

        return email

    except jwt.ExpiredSignatureError:
        raise Exception("Token has expired")
    except jwt.InvalidTokenError as e:
        raise Exception(f"Invalid token: {str(e)}")
