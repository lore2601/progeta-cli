"""Sign in through a real Chrome and read the session cookie over the DevTools protocol.

Progeta uses SAML with Google Workspace, so only a browser can complete the login. This module
drives a *dedicated* Chrome profile (never your everyday one): you sign in once, interactively;
later the same profile renews the Progeta session silently, because Google still knows you.

It speaks the Chrome DevTools Protocol over a minimal WebSocket client, so no extra dependency
is needed. Only the cookies of the Progeta host are requested.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import shutil
import socket
import struct
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from progeta_cli.errors import ProgetaError, SetupError

CHROME_NAMES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "chrome",
    "microsoft-edge",
)
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def find_chrome(env: dict[str, str] | None = None) -> str:
    env = env if env is not None else dict(os.environ)
    if env.get("PROGETA_BROWSER"):
        return env["PROGETA_BROWSER"]
    for name in CHROME_NAMES:
        path = shutil.which(name)
        if path:
            return path
    if Path(MAC_CHROME).exists():
        return MAC_CHROME
    raise SetupError(
        "No Chrome or Chromium found",
        hint="Install Chrome, or set PROGETA_BROWSER, or use `progeta auth login --cookie`.",
        reason="browserNotFound",
    )


# --------------------------------------------------------------------------- WebSocket


class WebSocket:
    """The least WebSocket client that DevTools needs: text frames, no TLS, no extensions."""

    def __init__(self, url: str, timeout: float = 10.0) -> None:
        parsed = urlparse(url)
        host, port = parsed.hostname or "127.0.0.1", parsed.port or 80
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise SetupError("DevTools endpoint must be local", reason="cdpNotLocal")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = parsed.path or "/"
        request = (
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise SetupError("DevTools closed the connection", reason="cdpHandshake")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise SetupError("DevTools refused the WebSocket upgrade", reason="cdpHandshake")
        self.buffer = head.split(b"\r\n\r\n", 1)[1]

    def _read(self, size: int) -> bytes:
        while len(self.buffer) < size:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise SetupError("DevTools closed the connection", reason="cdpClosed")
            self.buffer += chunk
        data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data

    def send(self, text: str) -> None:
        payload = text.encode()
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header += bytes([0x80 | 126]) + struct.pack(">H", length)
        else:
            header += bytes([0x80 | 127]) + struct.pack(">Q", length)
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + mask + masked)

    def recv(self) -> str:
        message = b""
        while True:
            b1, b2 = self._read(2)
            fin, opcode, length = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read(8))[0]
            payload = self._read(length)
            if opcode == 0x8:
                raise SetupError("DevTools closed the connection", reason="cdpClosed")
            if opcode in {0x1, 0x0}:
                message += payload
                if fin:
                    return message.decode()

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.sock.close()


class Cdp:
    """Request/response on top of :class:`WebSocket`."""

    def __init__(self, ws_url: str) -> None:
        self.ws = WebSocket(ws_url)
        self.next_id = 0

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        self.next_id += 1
        wanted = self.next_id
        self.ws.send(json.dumps({"id": wanted, "method": method, "params": params}))
        while True:
            message = json.loads(self.ws.recv())
            if message.get("id") == wanted:
                if "error" in message:
                    raise SetupError(f"DevTools error: {message['error']}", reason="cdpError")
                result = message.get("result")
                return result if isinstance(result, dict) else {}

    def close(self) -> None:
        self.ws.close()


def browser_ws_url(endpoint: str) -> str:
    """``http://127.0.0.1:9222`` -> the browser-level WebSocket URL."""
    parsed = urlparse(endpoint)
    if (parsed.hostname or "") not in {"127.0.0.1", "localhost", "::1"}:
        raise SetupError("The DevTools endpoint must be on localhost", reason="cdpNotLocal")
    try:
        data = requests.get(endpoint.rstrip("/") + "/json/version", timeout=5).json()
        return str(data["webSocketDebuggerUrl"])
    except (requests.RequestException, KeyError, ValueError) as exc:
        raise SetupError(
            f"No Chrome DevTools at {endpoint}",
            hint="Start Chrome with --remote-debugging-port=9222, or use `progeta auth login`.",
            reason="cdpUnavailable",
        ) from exc


def cookies_for(endpoint: str, base_url: str, name: str = "PHPSESSID") -> list[str]:
    """Values of cookie ``name`` for the Progeta host, from a running Chrome."""
    host = urlparse(base_url).hostname or ""
    cdp = Cdp(browser_ws_url(endpoint))
    try:
        cookies = cdp.call("Storage.getCookies").get("cookies", [])
    finally:
        cdp.close()
    values = []
    for cookie in cookies:
        domain = str(cookie.get("domain", "")).lstrip(".")
        if cookie.get("name") == name and (host == domain or host.endswith("." + domain)):
            values.append(str(cookie.get("value", "")))
    return values


# --------------------------------------------------------------------------- the dedicated Chrome


class Browser:
    """A Chrome with a persistent profile and a DevTools port picked by Chrome itself."""

    def __init__(self, profile: Path, *, headless: bool, chrome: str) -> None:
        self.profile = profile
        self.headless = headless
        self.chrome = chrome
        self.proc: subprocess.Popen[bytes] | None = None
        self.endpoint = ""

    def _keep_session_cookies(self) -> None:
        """Make Chrome store session cookies ("continue where you left off").

        Google's sign-in cookies can be session-only; without this they vanish when Chrome
        closes and the headless renewal finds a signed-out profile.
        """
        prefs_path = self.profile / "Default" / "Preferences"
        prefs: dict[str, Any] = {}
        if prefs_path.is_file():
            with contextlib.suppress(OSError, ValueError):
                prefs = json.loads(prefs_path.read_text(encoding="utf-8"))
        session = prefs.setdefault("session", {})
        if session.get("restore_on_startup") != 1:
            session["restore_on_startup"] = 1
            prefs_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            prefs_path.write_text(json.dumps(prefs), encoding="utf-8")

    def start(self, url: str, *, timeout: float = 20.0) -> None:
        self.profile.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._keep_session_cookies()
        port_file = self.profile / "DevToolsActivePort"
        with contextlib.suppress(FileNotFoundError):
            port_file.unlink()
        args = [
            self.chrome,
            f"--user-data-dir={self.profile}",
            "--remote-debugging-port=0",
            "--remote-debugging-address=127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
        ]
        if self.headless:
            args.append("--headless=new")
        args.append(url)
        self.proc = subprocess.Popen(  # noqa: S603
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise SetupError(
                    "Chrome exited immediately",
                    hint="Is the progeta profile already open in another Chrome? Close it.",
                    reason="browserExited",
                )
            if port_file.is_file():
                lines = port_file.read_text().splitlines()
                if lines and lines[0].isdigit():
                    self.endpoint = f"http://127.0.0.1:{lines[0]}"
                    return
            time.sleep(0.2)
        self.stop()
        raise SetupError("Chrome did not open its DevTools port", reason="browserTimeout")

    def stop(self) -> None:
        """Close Chrome gracefully so it flushes its cookie store (the Google login!)."""
        if self.proc is None:
            return
        if self.endpoint:
            with contextlib.suppress(ProgetaError, OSError, ValueError):
                cdp = Cdp(browser_ws_url(self.endpoint))
                try:
                    cdp.call("Browser.close")
                finally:
                    cdp.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


def wait_for_session(
    base_url: str,
    profile: Path,
    *,
    headless: bool,
    timeout: float,
    verify: Callable[[str], bool],
    chrome: str | None = None,
    poll: float = 1.5,
    log: Callable[[str], None] = lambda _m: None,
) -> str:
    """Open Progeta in the dedicated Chrome and return a ``PHPSESSID`` that ``verify`` accepts."""
    browser = Browser(profile, headless=headless, chrome=chrome or find_chrome())
    browser.start(base_url + "/")
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(poll)
            if browser.proc is not None and browser.proc.poll() is not None:
                raise ProgetaError(
                    "The browser was closed before the login finished",
                    reason="browserClosed",
                )
            try:
                candidates = cookies_for(browser.endpoint, base_url)
            except SetupError:
                continue
            for value in candidates:
                if verify(value):
                    return value
            log("waiting for the login to complete...")
        raise SetupError(
            "Login not completed in time"
            if not headless
            else "The saved Google login is not valid any more",
            hint="Run `progeta auth login --browser` and sign in again.",
            reason="loginTimeout",
        )
    finally:
        browser.stop()
