import re
from urllib.parse import urlsplit, urlunsplit

from config import settings
from social_django.strategy import DjangoStrategy

from . import utils


class DjangoJWTStrategy(DjangoStrategy):
    def __init__(self, storage, request=None, tpl=None):
        self.refresh_token = None
        self.otp_auth_token = None
        super(DjangoJWTStrategy, self).__init__(storage, request, tpl)

    def redirect(self, url):
        """
        This method is called multiple times by social_django in various situations.
        One of such cases is when the OAuth2 flow is complete and we redirect user
        back to the web app. In such case an HTTPOnly cookie should be set to a
        JWT created during this step.
        """
        response = super(DjangoJWTStrategy, self).redirect(url)

        if self._user_is_authenticated():
            if self.refresh_token:
                utils.set_auth_cookie(
                    response,
                    {
                        settings.ACCESS_TOKEN_COOKIE: str(self.refresh_token.access_token),
                        settings.REFRESH_TOKEN_COOKIE: str(self.refresh_token),
                    },
                )
            elif self.otp_auth_token:
                otp_validate_url = self._construct_otp_validate_url(url)
                response = super(DjangoJWTStrategy, self).redirect(otp_validate_url)
                cookie_secure = getattr(settings, "COOKIE_SECURE", True)
                cookie_samesite = getattr(settings, "COOKIE_SAMESITE", "Lax")
                response.set_cookie(
                    settings.OTP_AUTH_TOKEN_COOKIE,
                    str(self.otp_auth_token),
                    max_age=settings.COOKIE_MAX_AGE,
                    httponly=True,
                    secure=cookie_secure,
                    samesite=cookie_samesite,
                )

            # The token has a defined value, which means this is the
            # last step of the OAuth flow – we can flush the session
            self.session.flush()

        return response

    def set_jwt(self, token):
        self.refresh_token = token

    def set_otp_auth_token(self, token):
        self.otp_auth_token = token

    def _user_is_authenticated(self) -> bool:
        return self.refresh_token or self.otp_auth_token

    def _construct_otp_validate_url(self, url: str) -> str:
        """Points at the webapp's OTP form on the host of `url`, whatever page the sign-in started from.

        The query of `url` goes on to the form, as in password login, so its `redirect` still applies after validation.

        `url` is `next` after social_core sanitized it. `locale` comes straight from the request,
        so only a language tag such as "en" or "zh-hans" gets into the path: a value like "/evil.example"
        would turn a relative `url` into a redirect to another host.
        """
        locale = self.session_get("locale")
        if not isinstance(locale, str) or not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]+)*", locale):
            locale = settings.LANGUAGE_CODE
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc, f"/{locale}{settings.OTP_VALIDATE_PATH}", parts.query, ""))
