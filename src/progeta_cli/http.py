"""HTTP layer for Progeta: honest User-Agent, retries, allowlist, session cookie handling.

Redirects are followed by hand so that a bounce to the SAML login (the session expired) is
detected and reported as such, instead of silently fetching Google's sign-in page.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from progeta_cli import __version__
from progeta_cli.errors import AuthError, NetworkError, UpstreamError
from progeta_cli.session import Session

USER_AGENT = (
    f"Mozilla/5.0 (compatible; progeta-cli/{__version__}; +https://github.com/lore2601/progeta-cli)"
)
RETRY_STATUS = {429, 500, 502, 503, 504}
LOGIN_MARKERS = ("/saml/", "/user/login", "accounts.google.com")
MAX_REDIRECTS = 5


def _same_site(base_url: str, url: str) -> bool:
    return (urlparse(url).hostname or "") == (urlparse(base_url).hostname or "")


def expired(url: str) -> bool:
    return any(marker in url for marker in LOGIN_MARKERS)


class Http:
    """``requests`` wrapper bound to one :class:`Session`."""

    def __init__(
        self,
        session: Session,
        *,
        timeout: float = 20.0,
        retries: int = 2,
        backoff: float = 0.6,
        http: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.auth = session
        self.base_url = session.base_url
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.http = http or requests.Session()
        self.http.headers["User-Agent"] = USER_AGENT
        self.http.headers["Accept"] = "application/json, text/html;q=0.9, */*;q=0.5"
        self._sleep = sleep
        host = urlparse(self.base_url).hostname or ""
        if session.cookie:
            self.http.cookies.set("PHPSESSID", session.cookie, domain=host, path="/")
        if session.token:
            if session.token_header == "bearer":  # noqa: S105
                self.http.headers["Authorization"] = f"Bearer {session.token}"
            else:
                self.http.headers["x-api-key"] = session.token
        self.rotated = False

    def url(self, path: str) -> str:
        return path if path.startswith("http") else self.base_url + path

    @property
    def cookie(self) -> str | None:
        """The current ``PHPSESSID`` (the server may rotate it)."""
        host = urlparse(self.base_url).hostname or ""
        value = self.http.cookies.get("PHPSESSID", domain=host, path="/")
        return value or self.http.cookies.get("PHPSESSID")

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        data: Mapping[str, str] | None = None,
        json_body: Any = None,
        check_login: bool = True,
    ) -> requests.Response:
        url = self.url(path)
        if not _same_site(self.base_url, url):
            raise UpstreamError(
                f"Refusing to contact {urlparse(url).hostname!r}", reason="hostNotAllowed"
            )
        attempts = self.retries + 1
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                response = self._follow(method, url, params, data, json_body)
            except requests.RequestException as exc:
                last = exc
            else:
                if response.status_code not in RETRY_STATUS or attempt == attempts - 1:
                    return self._check(response, check_login)
                last = None
            if attempt < attempts - 1:
                self._sleep(self.backoff * (2**attempt))
        raise NetworkError(
            f"Could not reach Progeta: {last}",
            hint="Check your internet connection and retry.",
        )

    def _follow(
        self,
        method: str,
        url: str,
        params: Mapping[str, str] | None,
        data: Mapping[str, str] | None,
        json_body: Any,
    ) -> requests.Response:
        before = self.cookie
        for _ in range(MAX_REDIRECTS + 1):
            response = self.http.request(
                method,
                url,
                params=params,
                data=data,
                json=json_body,
                timeout=self.timeout,
                allow_redirects=False,
            )
            if self.cookie != before:
                self.rotated = True
            if response.is_redirect or response.is_permanent_redirect:
                target = urljoin(url, response.headers.get("Location", ""))
                if expired(target) or not _same_site(self.base_url, target):
                    raise AuthError(
                        "The Progeta session is no longer valid",
                        hint="Run `progeta auth refresh` or `progeta auth login`.",
                        reason="sessionExpired",
                    )
                url, method, params, data, json_body = target, "GET", None, None, None
                continue
            return response
        raise UpstreamError("Too many redirects", reason="redirectLoop")

    def get(self, path: str, **kw: Any) -> requests.Response:
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw: Any) -> requests.Response:
        return self.request("POST", path, **kw)

    @staticmethod
    def _check(response: requests.Response, check_login: bool) -> requests.Response:
        status = response.status_code
        if check_login and status in {401, 403}:
            raise AuthError(
                f"Progeta refused the credentials (HTTP {status})",
                hint="Run `progeta auth status`; an expired token needs `auth login --token`.",
                reason="sessionExpired",
            )
        if status >= 400:
            raise UpstreamError(
                f"Progeta answered HTTP {status}",
                http_status=status,
                hint="Retry later." if status >= 500 else None,
            )
        return response
