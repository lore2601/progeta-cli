"""Session keep-alive and silent renewal, plus the browser flow against a real Chrome."""

from __future__ import annotations

import http.server
import json
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import requests
import responses

from progeta_cli import auth, browser
from progeta_cli import config as cfg
from progeta_cli.errors import ProgetaError, SetupError
from progeta_cli.session import Session, SessionStore

from .conftest import BASE, COOKIE, fixture_json


def test_keepalive_renews_an_expired_session(
    env: dict[str, str], rsps: responses.RequestsMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SessionStore(env)
    store.save(Session(base_url=BASE, cookie=COOKIE))
    cfg.browser_profile_dir(env).mkdir(parents=True)  # a profile exists: renewal is possible
    rsps.add(responses.GET, BASE + "/user/ws/auth/loggeduser", json=fixture_json("loggedout.json"))

    def fake_refresh(store: SessionStore, env: Any, base_url: str, **_: Any) -> dict[str, Any]:
        store.save(Session(base_url=base_url, cookie="renewedcookie0123456789", method="browser"))
        return {"loggedIn": True}

    monkeypatch.setattr(auth, "refresh", fake_refresh)
    entries: list[dict[str, Any]] = []
    code = auth.keepalive(
        store, env, interval=60, once=True, auto_refresh=True, emit=entries.append
    )
    assert code == 0 and entries[0]["renewed"] is True and entries[0]["alive"] is True
    session = store.load()
    assert session is not None and session.cookie == "renewedcookie0123456789"


def test_keepalive_loops_and_survives_network_errors(
    env: dict[str, str], rsps: responses.RequestsMock
) -> None:
    store = SessionStore(env)
    store.save(Session(base_url=BASE, cookie=COOKIE))
    rsps.add(responses.GET, BASE + "/user/ws/auth/loggeduser", json=fixture_json("loggeduser.json"))
    rsps.add(
        responses.GET, BASE + "/user/ws/auth/loggeduser", body=requests.ConnectionError("down")
    )
    sleeps: list[float] = []
    entries: list[dict[str, Any]] = []
    auth.keepalive(
        store,
        env,
        interval=120,
        once=False,
        auto_refresh=False,
        emit=entries.append,
        sleep=sleeps.append,
        max_rounds=2,
    )
    assert sleeps == [120] and entries[0]["alive"] is True
    assert "error" in entries[1]  # offline: reported, not fatal
    session = store.load()
    assert session is not None and session.last_ok


def test_rotated_cookie_is_saved_by_ping(env: dict[str, str], rsps: responses.RequestsMock) -> None:
    store = SessionStore(env)
    session = Session(base_url=BASE, cookie=COOKIE)
    store.save(session)
    rsps.add(
        responses.GET,
        BASE + "/user/ws/auth/loggeduser",
        json=fixture_json("loggeduser.json"),
        headers={"Set-Cookie": "PHPSESSID=rotatedcookie0123456789; Path=/; Secure; HttpOnly"},
    )
    result = auth.ping(store, session)
    assert result["alive"] and result["rotated"]
    saved = store.load()
    assert saved is not None and saved.cookie == "rotatedcookie0123456789"


def test_refresh_without_profile_explains_what_to_do(env: dict[str, str]) -> None:
    with pytest.raises(SetupError) as info:
        auth.refresh(SessionStore(env), env, BASE)
    assert info.value.reason == "noBrowserProfile"


def test_cdp_endpoint_must_be_local() -> None:
    with pytest.raises(SetupError):
        browser.browser_ws_url("http://example.com:9222")


# --------------------------------------------------------------------- real Chrome


class FakeProgeta(http.server.BaseHTTPRequestHandler):
    """Hands out a session cookie on ``/`` and treats it as logged in (SAML already done)."""

    sessions: set[str] = set()  # noqa: RUF012

    def log_message(self, *_: Any) -> None:
        pass

    def do_GET(self) -> None:
        if self.path.startswith("/user/ws/auth/loggeduser"):
            cookie = self.headers.get("Cookie", "")
            ok = any(f"PHPSESSID={s}" in cookie for s in self.sessions)
            body = json.dumps(
                {"errors": [], "data": {"status": "loggedin" if ok else "loggedout"}, "meta": []}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        else:
            token = "fakechromesession0123456789"
            self.sessions.add(token)
            body = b"<html><body>hello</body></html>"
            self.send_response(200)
            self.send_header("Set-Cookie", f"PHPSESSID={token}; Path=/; HttpOnly")
            self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def fake_site() -> Iterator[str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeProgeta)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


CHROME = next((p for n in browser.CHROME_NAMES if (p := shutil.which(n))), None)


@pytest.mark.skipif(CHROME is None, reason="Chrome not installed")
def test_headless_browser_session_is_read_over_cdp(fake_site: str, tmp_path: Path) -> None:
    assert CHROME is not None
    try:
        value = browser.wait_for_session(
            fake_site,
            tmp_path / "profile",
            headless=True,
            timeout=40,
            verify=lambda v: auth.check_cookie(fake_site, v) is not None,
            chrome=CHROME,
        )
    except ProgetaError as exc:  # sandboxed CI without usable Chrome
        pytest.skip(f"Chrome could not run here: {exc.message}")
    assert value == "fakechromesession0123456789"
