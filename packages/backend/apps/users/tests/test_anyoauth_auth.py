import base64
import hashlib
import json
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from django.conf import settings
from django.urls import reverse
from rest_framework_simplejwt.settings import api_settings as jwt_api_settings
from rest_framework_simplejwt.tokens import AccessToken
from social_django.models import UserSocialAuth

from apps.multitenancy.constants import TenantType
from apps.multitenancy.models import Tenant
from .. import models

pytestmark = pytest.mark.django_db

EMAIL = "any.user@example.com"
SUBJECT = "any-sub-123"
CODE = "provider-auth-code"
NEXT_URL = "http://localhost:3000/en/home"
PROFILE = {
    "subject": SUBJECT,
    "provider": "google",
    "providerSubject": "google-uid-1",
    "name": "Any User",
    "username": "anyuser",
    "email": EMAIL,
    "emailVerified": True,
    "avatarUrl": "https://avatars.example/any.png",
}


@pytest.fixture(autouse=True)
def anyoauth_settings(settings):
    settings.SOCIAL_AUTH_ANYOAUTH_KEY = "anyoauth-key"
    settings.SOCIAL_AUTH_ANYOAUTH_SECRET = "anyoauth-secret"
    settings.SOCIAL_AUTH_ANYOAUTH_PROVIDER = "google"
    settings.SOCIAL_AUTH_ANYOAUTH_BASE_URL = "https://api.anyoauth.com"
    settings.SOCIAL_AUTH_ALLOWED_REDIRECT_HOSTS = ["localhost:3000"]


def fake_response(url, payload):
    response = requests.Response()
    response.status_code = 200
    response.url = url
    response.headers["Content-Type"] = "application/json"
    response._content = json.dumps(payload).encode()
    return response


@pytest.fixture
def provider_calls(mocker):
    """Answers AnyOAuth's token exchange and profile request; any other HTTP call fails the test."""
    calls = []

    def request(session, method, url, **kwargs):
        calls.append({"method": method, "url": url, **kwargs})
        path = urlparse(url).path
        if path == "/v1/token":
            payload = {"access_token": "provider-access-token", "token_type": "Bearer", "expires_in": 900}
        elif path == "/v1/profile":
            payload = PROFILE
        else:
            raise AssertionError(f"Unexpected HTTP call: {method} {url}")
        return fake_response(url, payload)

    mocker.patch.object(requests.Session, "request", autospec=True, side_effect=request)
    return calls


def begin(client, next_url=NEXT_URL, locale="en"):
    response = client.get(reverse("social:begin", args=["anyoauth"]), {"next": next_url, "locale": locale})
    assert response.status_code == 302
    return response


def auth_params(response):
    return parse_qs(urlparse(response["Location"]).query)


def complete(client, state):
    return client.get(reverse("social:complete", args=["anyoauth"]), {"code": CODE, "state": state})


def sign_in(client):
    response = begin(client)
    return complete(client, auth_params(response)["state"][0]), response


def test_begin_redirects_with_provider_state_and_pkce(client, provider_calls):
    response = begin(client)

    location = urlparse(response["Location"])
    params = auth_params(response)
    assert f"{location.scheme}://{location.netloc}{location.path}" == "https://api.anyoauth.com/authorize"
    assert params["provider"] == ["google"]
    assert params["client_id"] == ["anyoauth-key"]
    assert params["response_type"] == ["code"]
    assert params["code_challenge_method"] == ["S256"]
    assert 43 <= len(params["code_challenge"][0]) <= 128
    assert params["state"][0]
    assert params["redirect_uri"][0].endswith("/auth/social/complete/anyoauth/")


def test_complete_creates_user_tenant_and_uses_pkce(client, provider_calls):
    response, begin_response = sign_in(client)

    assert response.status_code == 302
    assert response["Location"] == NEXT_URL
    user = models.User.objects.get(email=EMAIL)
    assert Tenant.objects.filter(creator=user, type=TenantType.DEFAULT).count() == 1
    access_token = AccessToken(response.cookies[settings.ACCESS_TOKEN_COOKIE].value)
    assert access_token[jwt_api_settings.USER_ID_CLAIM] == user.id
    assert response.cookies[settings.REFRESH_TOKEN_COOKIE].value

    social_auth = UserSocialAuth.objects.get(provider="anyoauth", uid=SUBJECT)
    assert social_auth.user == user

    token_call, profile_call = provider_calls
    assert urlparse(token_call["url"]).path == "/v1/token"
    assert token_call["data"]["code"] == CODE
    assert "provider" not in token_call["data"]
    code_verifier = token_call["data"]["code_verifier"]
    assert 43 <= len(code_verifier) <= 128
    expected_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).rstrip(b"=").decode()
    assert auth_params(begin_response)["code_challenge"] == [expected_challenge]
    assert profile_call["method"] == "GET"
    assert urlparse(profile_call["url"]).path == "/v1/profile"
    assert profile_call["headers"]["Authorization"] == "Bearer provider-access-token"


def test_profile_without_subject_is_rejected(client, mocker):
    def request(session, method, url, **kwargs):
        if urlparse(url).path == "/v1/token":
            payload = {"access_token": "provider-access-token", "token_type": "Bearer", "expires_in": 900}
        elif urlparse(url).path == "/v1/profile":
            payload = {"email": EMAIL, "name": "Any User"}
        else:
            raise AssertionError(f"Unexpected HTTP call: {method} {url}")
        return fake_response(url, payload)

    mocker.patch.object(requests.Session, "request", autospec=True, side_effect=request)

    response, _ = sign_in(client)

    assert response.status_code == 302
    assert settings.ACCESS_TOKEN_COOKIE not in response.cookies
    assert not models.User.objects.filter(email=EMAIL).exists()


def test_provider_setting_selects_upstream_provider(client, provider_calls, settings):
    settings.SOCIAL_AUTH_ANYOAUTH_PROVIDER = "github"

    response = begin(client)

    assert auth_params(response)["provider"] == ["github"]


def test_invalid_provider_is_rejected(client, provider_calls, settings):
    settings.SOCIAL_AUTH_ANYOAUTH_PROVIDER = "okta"

    response = client.get(reverse("social:begin", args=["anyoauth"]), {"next": NEXT_URL, "locale": "en"})

    assert response.status_code == 302
    assert response["Location"] == settings.SOCIAL_AUTH_LOGIN_ERROR_URL


def test_base_url_must_be_https_except_loopback(client, provider_calls, settings):
    settings.SOCIAL_AUTH_ANYOAUTH_BASE_URL = "http://api.anyoauth.com"
    response = client.get(reverse("social:begin", args=["anyoauth"]), {"next": NEXT_URL, "locale": "en"})
    assert response.status_code == 302
    assert response["Location"] == settings.SOCIAL_AUTH_LOGIN_ERROR_URL

    settings.SOCIAL_AUTH_ANYOAUTH_BASE_URL = "http://localhost:8787"
    response = begin(client)
    assert response["Location"].startswith("http://localhost:8787/authorize?")
