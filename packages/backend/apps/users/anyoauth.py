from urllib.parse import urlsplit

from social_core.backends.oauth import BaseOAuth2PKCE
from social_core.exceptions import AuthFailed

DEFAULT_BASE_URL = "https://api.anyoauth.com"
PROVIDERS = ("google", "github", "email")


class AnyOAuthOAuth2(BaseOAuth2PKCE):
    """AnyOAuth OAuth 2.0 backend using state and PKCE S256.

    AnyOAuth brokers Google, GitHub and passwordless email. The profile is read from
    /v1/profile and the project-scoped ``subject`` is used as the provider UID.
    """

    name = "anyoauth"
    REDIRECT_STATE = False
    STATE_PARAMETER = True
    DEFAULT_USE_PKCE = True
    PKCE_DEFAULT_CODE_CHALLENGE_METHOD = "S256"
    ACCESS_TOKEN_METHOD = "POST"
    DEFAULT_SCOPE = []

    @property
    def base_url(self) -> str:
        value = str(self.setting("BASE_URL", DEFAULT_BASE_URL)).rstrip("/")
        parts = urlsplit(value)
        loopback = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if parts.scheme != "https" and not (parts.scheme == "http" and loopback):
            raise AuthFailed(self, "AnyOAuth base URL must use HTTPS (HTTP is allowed only for loopback)")
        if not parts.hostname or parts.path not in ("", "/") or parts.query or parts.fragment or parts.username:
            raise AuthFailed(self, "AnyOAuth base URL must be an origin without a path, query or credentials")
        return value

    @property
    def provider(self) -> str:
        value = str(self.setting("PROVIDER", "google")).lower()
        if value not in PROVIDERS:
            raise AuthFailed(self, f"AnyOAuth provider must be one of: {', '.join(PROVIDERS)}")
        return value

    def authorization_url(self) -> str:
        return f"{self.base_url}/authorize"

    def access_token_url(self) -> str:
        return f"{self.base_url}/v1/token"

    def auth_extra_arguments(self) -> dict:
        extra = dict(super().auth_extra_arguments())
        # The upstream provider is owned by the backend setting and can never be injected.
        extra.pop("provider", None)
        return extra

    def auth_params(self, state=None):
        params = super().auth_params(state)
        params["provider"] = self.provider
        return params

    def user_data(self, access_token, *args, **kwargs):
        data = self.get_json(
            f"{self.base_url}/v1/profile",
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        )
        if not isinstance(data, dict) or not isinstance(data.get("subject"), str) or not data["subject"]:
            raise AuthFailed(self, "AnyOAuth returned an invalid profile")
        return data

    def get_user_id(self, details, response):
        return response["subject"]

    def get_user_details(self, response):
        email = response.get("email") or ""
        username = response.get("username") or (email.split("@", 1)[0] if email else response["subject"])
        fullname = response.get("name") or username
        fullname, first_name, last_name = self.get_user_names(fullname)
        return {
            "username": username,
            "email": email,
            "fullname": fullname,
            "first_name": first_name,
            "last_name": last_name,
        }
