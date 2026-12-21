import json
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from django.conf import settings
from django.urls import reverse
from rest_framework_simplejwt.settings import api_settings as jwt_api_settings
from rest_framework_simplejwt.tokens import AccessToken

from apps.multitenancy.constants import TenantType
from apps.multitenancy.models import Tenant
from .. import models

pytestmark = pytest.mark.django_db

EMAIL = "social.user@example.com"
CODE = "provider-auth-code"
NEXT_URL = "http://localhost:3000/en/home"
PROFILES = {
    "google-oauth2": {"sub": "google-uid-1", "email": EMAIL, "name": "Social User"},
    "facebook": {"id": "facebook-uid-1", "email": EMAIL, "name": "Social User"},
}
AUTHORIZATION_URLS = {
    "google-oauth2": "https://accounts.google.com/",
    "facebook": "https://www.facebook.com/",
}
BACKENDS = pytest.mark.parametrize("backend", ["google-oauth2", "facebook"])


@pytest.fixture(autouse=True)
def social_settings(settings):
    settings.SOCIAL_AUTH_GOOGLE_OAUTH2_KEY = "google-key"
    settings.SOCIAL_AUTH_GOOGLE_OAUTH2_SECRET = "google-secret"
    settings.SOCIAL_AUTH_FACEBOOK_KEY = "facebook-key"
    settings.SOCIAL_AUTH_FACEBOOK_SECRET = "facebook-secret"
    settings.SOCIAL_AUTH_ALLOWED_REDIRECT_HOSTS = ["localhost:3000"]


@pytest.fixture
def provider_calls(mocker, backend):
    """Answers the provider's token exchange and profile request; any other HTTP call fails the test.

    Patching requests' Session.request catches every call `requests` makes, so no test reaches the network.
    """
    calls = []

    def request(session, method, url, **kwargs):
        calls.append({"method": method, "url": url, **kwargs})
        path = urlparse(url).path
        if path.endswith(("/token", "/access_token")):
            payload = {"access_token": "provider-access-token", "token_type": "Bearer", "expires_in": 3600}
        elif path.endswith(("/userinfo", "/me")):
            payload = PROFILES[backend]
        else:
            raise AssertionError(f"Unexpected HTTP call: {method} {url}")
        response = requests.Response()
        response.status_code = 200
        response.url = url
        response.headers["Content-Type"] = "application/json"
        response._content = json.dumps(payload).encode()
        return response

    mocker.patch.object(requests.Session, "request", autospec=True, side_effect=request)
    return calls


def begin(client, backend, next_url=NEXT_URL, locale="en"):
    response = client.get(reverse("social:begin", args=[backend]), {"next": next_url, "locale": locale})
    assert response.status_code == 302
    return response


def complete(client, backend, state):
    return client.get(reverse("social:complete", args=[backend]), {"code": CODE, "state": state})


def state_of(begin_response):
    return parse_qs(urlparse(begin_response["Location"]).query)["state"][0]


def sign_in(client, backend, next_url=NEXT_URL, locale="en"):
    return complete(client, backend, state_of(begin(client, backend, next_url, locale)))


def default_tenants(user):
    return Tenant.objects.filter(creator=user, type=TenantType.DEFAULT)


@BACKENDS
def test_begin_redirects_to_provider_with_state(client, backend, provider_calls):
    response = begin(client, backend)

    assert response["Location"].startswith(AUTHORIZATION_URLS[backend])
    assert state_of(response)


@BACKENDS
def test_complete_creates_user_with_default_tenant_and_sets_auth_cookies(client, backend, provider_calls):
    response = sign_in(client, backend)

    assert response.status_code == 302
    assert response["Location"] == NEXT_URL
    user = models.User.objects.get(email=EMAIL)
    assert default_tenants(user).count() == 1
    access_token = AccessToken(response.cookies[settings.ACCESS_TOKEN_COOKIE].value)
    assert access_token[jwt_api_settings.USER_ID_CLAIM] == user.id
    assert response.cookies[settings.REFRESH_TOKEN_COOKIE].value
    token_exchange = provider_calls[0]
    assert CODE in {**(token_exchange.get("data") or {}), **(token_exchange.get("params") or {})}.values()


@BACKENDS
def test_complete_for_returning_user_reuses_user_and_tenant(client, backend, provider_calls):
    first_response = sign_in(client, backend)
    assert first_response.cookies[settings.ACCESS_TOKEN_COOKIE].value
    user = models.User.objects.get(email=EMAIL)
    tenant_ids = list(default_tenants(user).values_list("id", flat=True))
    assert len(tenant_ids) == 1

    response = sign_in(client, backend)

    assert response["Location"] == NEXT_URL
    access_token = AccessToken(response.cookies[settings.ACCESS_TOKEN_COOKIE].value)
    assert access_token[jwt_api_settings.USER_ID_CLAIM] == user.id
    assert models.User.objects.filter(email=EMAIL).count() == 1
    assert list(default_tenants(user).values_list("id", flat=True)) == tenant_ids


@BACKENDS
def test_complete_for_user_with_otp_sets_otp_cookie_and_redirects_to_otp_validation(
    client, backend, provider_calls, user_factory
):
    user_factory(email=EMAIL, otp_enabled=True, otp_verified=True)

    response = sign_in(client, backend, next_url="http://localhost:3000/en/auth/login?redirect=%2Fen%2Fprofile")

    assert response.status_code == 302
    # The query goes on to the OTP form, which reads `redirect` after validation, as in password login.
    assert response["Location"] == f"http://localhost:3000/en{settings.OTP_VALIDATE_PATH}?redirect=%2Fen%2Fprofile"
    assert response.cookies[settings.OTP_AUTH_TOKEN_COOKIE].value
    assert settings.ACCESS_TOKEN_COOKIE not in response.cookies
    assert settings.REFRESH_TOKEN_COOKIE not in response.cookies


@BACKENDS
@pytest.mark.parametrize("locale", ["pl", "zh"])
def test_complete_for_user_with_otp_keeps_locale_in_otp_validation_url(
    client, backend, provider_calls, user_factory, locale
):
    user_factory(email=EMAIL, otp_enabled=True, otp_verified=True)

    response = sign_in(client, backend, locale=locale)

    assert response["Location"] == f"http://localhost:3000/{locale}{settings.OTP_VALIDATE_PATH}"


@BACKENDS
@pytest.mark.parametrize(
    "next_url, expected_location",
    [
        (NEXT_URL, f"http://localhost:3000/en{settings.OTP_VALIDATE_PATH}"),
        # A disallowed `next` falls back to a relative URL, where "//evil.example" would read as a host.
        ("https://evil.example/", f"/en{settings.OTP_VALIDATE_PATH}"),
    ],
)
def test_complete_for_user_with_otp_ignores_unknown_locale(
    client, backend, provider_calls, user_factory, next_url, expected_location
):
    user_factory(email=EMAIL, otp_enabled=True, otp_verified=True)

    response = sign_in(client, backend, next_url=next_url, locale="/evil.example")

    assert response["Location"] == expected_location
    assert response.cookies[settings.OTP_AUTH_TOKEN_COOKIE].value


@BACKENDS
def test_complete_with_wrong_state_sets_no_auth_cookies(client, backend, provider_calls):
    begin(client, backend)

    response = complete(client, backend, "wrong-state")

    assert response.status_code == 302
    assert settings.ACCESS_TOKEN_COOKIE not in response.cookies
    assert settings.REFRESH_TOKEN_COOKIE not in response.cookies
    assert settings.OTP_AUTH_TOKEN_COOKIE not in response.cookies
    assert not models.User.objects.filter(email=EMAIL).exists()
    assert provider_calls == []


@BACKENDS
def test_complete_never_redirects_to_next_outside_allowed_hosts(client, backend, provider_calls):
    response = sign_in(client, backend, next_url="https://evil.example.com/steal")

    assert response.status_code == 302
    assert response["Location"] == settings.LOGIN_REDIRECT_URL
    # Sign-in still succeeds, so the safe redirect comes from dropping `next`, not from the error path.
    assert response.cookies[settings.ACCESS_TOKEN_COOKIE].value
