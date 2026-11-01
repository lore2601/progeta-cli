"""Login, session health, silent renewal and keep-alive.

Ways in (``progeta auth login``):

* ``--token``: a personal access token from Progeta's *Access Tokens* page, sent as
  ``x-api-key``. Verified on the real site; simplest and most durable (no Google, no Chrome).
* ``--browser``: a dedicated Chrome profile opens Progeta; you sign in with Google once. The
  profile keeps the Google login, so ``progeta auth refresh`` can later renew the Progeta
  session headlessly, with no interaction.
* ``--cdp URL``: read the cookie from a Chrome you already started with remote debugging.
* ``--cookie``: paste the ``PHPSESSID`` cookie (hidden prompt, stdin, or PROGETA_SESSION_COOKIE).

A live session is kept alive by pinging the login-status endpoint (``auth keepalive``) and by
renewing it when it still expires (``auth refresh``, or automatically when the profile exists).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

from progeta_cli import browser
from progeta_cli import config as cfg
from progeta_cli.client import Progeta
from progeta_cli.errors import AuthError, NetworkError, ProgetaError, SetupError
from progeta_cli.http import Http
from progeta_cli.session import Session, SessionStore, now_iso


def check_cookie(base_url: str, cookie: str, *, http: Any = None) -> dict[str, Any] | None:
    """The ``loggeduser`` data when ``cookie`` is a live session, else ``None``."""
    api = Progeta(Http(Session(base_url=base_url, cookie=cookie), retries=0, http=http))
    try:
        user = api.logged_user()
    except (AuthError, ProgetaError):
        return None
    return user if user.get("status") == "loggedin" else None


def _user_summary(user: Mapping[str, Any]) -> dict[str, Any]:
    data = user.get("userdata")
    if not isinstance(data, dict):
        return {}
    keep = ("username", "name", "surname", "email", "fullname", "displayname")
    return {k: data[k] for k in keep if k in data and isinstance(data[k], str | int)}


def save_cookie(
    store: SessionStore, base_url: str, cookie: str, user: Mapping[str, Any], method: str
) -> dict[str, Any]:
    stamp = now_iso()
    previous = store.load()
    session = Session(
        base_url=base_url,
        method=method,
        cookie=cookie,
        token=previous.token if previous else None,
        token_header=previous.token_header if previous else "x-api-key",
        saved_at=stamp,
        last_ok=stamp,
        refreshed_at=stamp if method == "browser" else None,
        user=_user_summary(user),
    )
    store.save(session)
    return {"loggedIn": True, "method": method, "store": str(store.path), "user": session.user}


def login_cookie(store: SessionStore, base_url: str, cookie: str, method: str) -> dict[str, Any]:
    user = check_cookie(base_url, cookie)
    if user is None:
        raise AuthError(
            "Progeta does not accept that cookie (logged out or expired)",
            hint="Sign in to Progeta in your browser and copy a fresh PHPSESSID value.",
            reason="cookieRejected",
        )
    return save_cookie(store, base_url, cookie, user, method)


def login_token(store: SessionStore, base_url: str, token: str, header: str) -> dict[str, Any]:
    """Store a personal access token and probe whether Progeta accepts it."""
    session = Session(
        base_url=base_url, method="token", token=token, token_header=header, saved_at=now_iso()
    )
    api = Progeta(Http(session, retries=0))
    verified = False
    detail = "not verified"
    try:
        user = api.logged_user()
        verified = user.get("status") == "loggedin"
        detail = "accepted" if verified else "Progeta still reports a logged-out user"
    except ProgetaError as exc:
        detail = exc.message
    if verified:
        session.last_ok = session.saved_at
    store.save(session)
    result: dict[str, Any] = {
        "loggedIn": verified,
        "method": "token",
        "tokenHeader": header,
        "store": str(store.path),
        "detail": detail,
    }
    if not verified:
        result["warning"] = (
            "Token saved, but Progeta did not treat it as a login on the web endpoints the CLI "
            "uses. Try `--token-header bearer`, or use `progeta auth login --browser`."
        )
    return result


def login_browser(
    store: SessionStore,
    env: Mapping[str, str],
    base_url: str,
    *,
    headless: bool,
    timeout: float,
    log: Callable[[str], None],
) -> dict[str, Any]:
    cookie = browser.wait_for_session(
        base_url,
        cfg.browser_profile_dir(env),
        headless=headless,
        timeout=timeout,
        verify=lambda value: check_cookie(base_url, value) is not None,
        chrome=browser.find_chrome(dict(env)),
        log=log,
    )
    user = check_cookie(base_url, cookie) or {}
    return save_cookie(store, base_url, cookie, user, "browser")


def refresh(
    store: SessionStore,
    env: Mapping[str, str],
    base_url: str,
    *,
    timeout: float = 60.0,
    log: Callable[[str], None] = lambda _m: None,
) -> dict[str, Any]:
    """Renew the session headlessly with the saved Chrome profile (no interaction)."""
    profile = cfg.browser_profile_dir(env)
    if not profile.is_dir():
        raise SetupError(
            "No browser profile to renew the session with",
            hint="Run `progeta auth login --browser` once to sign in with Google.",
            reason="noBrowserProfile",
        )
    return login_browser(store, env, base_url, headless=True, timeout=timeout, log=log)


def can_renew(env: Mapping[str, str]) -> bool:
    return cfg.browser_profile_dir(env).is_dir()


def ping(store: SessionStore, session: Session, *, http: Any = None) -> dict[str, Any]:
    """One keep-alive call: also stores a rotated cookie and the time of the last success."""
    client = Http(session, retries=1, http=http)
    api = Progeta(client)
    user = api.logged_user()
    ok = user.get("status") == "loggedin"
    if ok:
        session.last_ok = now_iso()
        if client.cookie and client.cookie != session.cookie:
            session.cookie = client.cookie
        store.save(session)
    return {"alive": ok, "at": now_iso(), "rotated": client.rotated}


def keepalive(
    store: SessionStore,
    env: Mapping[str, str],
    *,
    interval: int,
    once: bool,
    auto_refresh: bool,
    emit: Callable[[dict[str, Any]], None],
    sleep: Callable[[float], None] = time.sleep,
    max_rounds: int | None = None,
) -> int:
    """Ping forever (or once). On expiry, renew with the browser profile if allowed.

    Returns 0 when the last ping found a live session, 2 when it could not be kept alive.
    """
    rounds = 0
    alive = False
    while True:
        rounds += 1
        session = store.load()
        if session is None:
            raise AuthError("Not logged in", hint="Run `progeta auth login`.")
        entry: dict[str, Any]
        expired = False
        try:
            entry = ping(store, session)
            alive = bool(entry["alive"])
            expired = not alive
        except NetworkError as exc:  # offline: keep the last verdict, try again later
            entry = {"alive": alive, "at": now_iso(), "error": exc.message}
        except AuthError:
            alive, expired = False, True
            entry = {"alive": False, "at": now_iso()}
        if expired:
            entry["error"] = "session expired"
            if not auto_refresh:
                pass
            elif can_renew(env):
                try:
                    renewed = refresh(store, env, session.base_url)
                    alive = bool(renewed["loggedIn"])
                    entry.update(alive=alive, renewed=alive)
                    entry.pop("error", None)
                except ProgetaError as exc:
                    entry["renewError"] = exc.message
            else:
                entry["hint"] = "Run `progeta auth login --browser` to enable automatic renewal."
        emit(entry)
        if once or (max_rounds is not None and rounds >= max_rounds):
            return 0 if alive else int(AuthError.exit_code)
        sleep(interval)


def status(store: SessionStore, env: Mapping[str, str], *, online: bool = True) -> dict[str, Any]:
    """Describe the login without printing any secret."""
    session = store.load()
    result: dict[str, Any] = {
        "store": str(store.path),
        "canRenewHeadless": can_renew(env),
    }
    if session is None:
        result.update(loggedIn=False, hint="Run `progeta auth login`.")
        return result
    result.update(session.public())
    if online:
        try:
            user = Progeta(Http(session, retries=1)).logged_user()
            result["loggedIn"] = user.get("status") == "loggedin"
        except AuthError:
            result["loggedIn"] = False
        except NetworkError as exc:
            result["loggedIn"] = None
            result["error"] = exc.message
        if result.get("loggedIn") is False:
            result["hint"] = (
                "Run `progeta auth refresh`."
                if result["canRenewHeadless"]
                else "Token expired or revoked? Make a new one: `progeta auth login --token`."
                if session.token
                else "Run `progeta auth login --token` or `--browser`."
            )
    return result


def systemd_unit(executable: str, interval: int) -> tuple[str, str]:
    """A user service plus the command to enable it (printed, never installed silently)."""
    unit = (
        "[Unit]\nDescription=Keep the Progeta session alive (progeta-cli)\n"
        "After=network-online.target\n\n"
        f"[Service]\nExecStart={executable} auth keepalive --interval {interval}\n"
        "Restart=on-failure\nRestartSec=60\n\n[Install]\nWantedBy=default.target\n"
    )
    return unit, "systemctl --user daemon-reload && systemctl --user enable --now progeta-keepalive"
