import pytest
from unittest.mock import patch, MagicMock
from django.test import RequestFactory
from jobs.cloudflare_auth import verify_cloudflare_jwt, get_public_keys, _cached_keys
from jobs.middleware import CloudflareAuthMiddleware


def test_verify_cloudflare_jwt_missing_header():
    """Should raise when Cf-Access-Jwt-Assertion header is missing."""
    request = MagicMock()
    request.headers.get.return_value = None
    with pytest.raises(Exception, match="Missing Cloudflare JWT"):
        verify_cloudflare_jwt(request)


@patch("jobs.cloudflare_auth.requests.get")
def test_get_public_keys_caches_result(mock_get):
    """Public keys should be fetched only once and cached."""
    from jobs.cloudflare_auth import get_public_keys, _cached_keys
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


@pytest.mark.django_db
def test_cloudflare_middleware_debug_mode_auto_authenticates(settings):
    """In DEBUG mode, middleware should authenticate as first user."""
    from django.contrib.auth import get_user_model
    from unittest.mock import MagicMock

    User = get_user_model()

    settings.DEBUG = True
    User.objects.create_user(username="testuser", email="test@example.com")

    factory = RequestFactory()
    request = factory.get("/")
    request.user = None
    request.session = MagicMock()  # Mock session for django_login

    def dummy_get_response(req):
        from django.http import HttpResponse

        return HttpResponse("ok")

    middleware = CloudflareAuthMiddleware(dummy_get_response)
    middleware(request)

    assert request.user.is_authenticated
    assert request.user.email == "test@example.com"
