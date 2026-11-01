"""The DevTools client and the Chrome launcher, against a fake DevTools server (no Chrome)."""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import socketserver
import struct
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from progeta_cli import browser
from progeta_cli.errors import ProgetaError, SetupError

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
COOKIES = [
    {"name": "PHPSESSID", "value": "stale0123456789", "domain": "example.progeta.com"},
    {"name": "PHPSESSID", "value": "fresh0123456789", "domain": ".progeta.com"},
    {"name": "PHPSESSID", "value": "other0123456789", "domain": "example.com"},
    {"name": "x" * 10, "value": "v" * 70000, "domain": "example.progeta.com"},  # 64-bit length
]


def _read_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError
        data += chunk
    return data


def _frame(payload: bytes) -> bytes:
    if len(payload) < 126:
        return bytes([0x81, len(payload)]) + payload
    if len(payload) < 65536:
        return bytes([0x81, 126]) + struct.pack(">H", len(payload)) + payload
    return bytes([0x81, 127]) + struct.pack(">Q", len(payload)) + payload


class Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        sock = self.request
        head = b""
        while b"\r\n\r\n" not in head:
            head += sock.recv(4096)
        first = head.split(b"\r\n", 1)[0].decode()
        port = self.server.server_address[1]  # type: ignore[attr-defined]
        if "/json/version" in first:
            body = json.dumps({"webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/devtools/x"})
            sock.sendall(
                f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}"
                f"\r\nConnection: close\r\n\r\n{body}".encode()
            )
            return
        key = next(
            line.split(b":", 1)[1].strip()
            for line in head.split(b"\r\n")
            if line.lower().startswith(b"sec-websocket-key")
        )
        accept = base64.b64encode(hashlib.sha1(key + GUID).digest()).decode()  # noqa: S324
        sock.sendall(
            (
                "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n"
            ).encode()
        )
        try:
            while True:
                _b1, b2 = _read_exact(sock, 2)
                length = b2 & 0x7F
                if length == 126:
                    length = struct.unpack(">H", _read_exact(sock, 2))[0]
                mask = _read_exact(sock, 4)
                raw = _read_exact(sock, length)
                message = json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(raw)))
                if message["method"] == "Storage.getCookies":
                    reply: dict[str, Any] = {"id": message["id"], "result": {"cookies": COOKIES}}
                else:
                    reply = {"id": message["id"], "error": {"message": "nope"}}
                sock.sendall(_frame(json.dumps(reply).encode()))
        except ConnectionError:
            return


@pytest.fixture
def devtools() -> Iterator[str]:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_cookies_are_read_for_the_progeta_host_only(devtools: str) -> None:
    values = browser.cookies_for(devtools, "https://example.progeta.com")
    assert values == ["stale0123456789", "fresh0123456789"]


def test_cdp_errors_are_reported(devtools: str) -> None:
    cdp = browser.Cdp(browser.browser_ws_url(devtools))
    try:
        with pytest.raises(SetupError) as info:
            cdp.call("Page.explode")
    finally:
        cdp.close()
    assert info.value.reason == "cdpError"


def test_websocket_refuses_remote_hosts_and_missing_chrome() -> None:
    with pytest.raises(SetupError):
        browser.WebSocket("ws://example.com:1/x")
    with pytest.raises(SetupError):
        browser.browser_ws_url("http://127.0.0.1:1")  # nothing listens there
    assert browser.find_chrome({"PROGETA_BROWSER": "/opt/chrome"}) == "/opt/chrome"


@pytest.mark.skipif(sys.platform == "win32", reason="needs an executable script")
def test_wait_for_session_launches_chrome_and_picks_the_live_cookie(
    devtools: str, tmp_path: Path
) -> None:
    port = devtools.rsplit(":", 1)[1]
    chrome = tmp_path / "fake-chrome"
    chrome.write_text(
        f"#!{sys.executable}\n"
        "import sys, time, pathlib\n"
        "profile = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--user-data-dir='))\n"
        f"pathlib.Path(profile, 'DevToolsActivePort').write_text('{port}\\n/devtools/browser/x')\n"
        "time.sleep(60)\n"
    )
    chrome.chmod(0o755)
    value = browser.wait_for_session(
        "https://example.progeta.com",
        tmp_path / "profile",
        headless=True,
        timeout=20,
        verify=lambda v: v == "fresh0123456789",
        chrome=str(chrome),
        poll=0.1,
    )
    assert value == "fresh0123456789"


@pytest.mark.skipif(sys.platform == "win32", reason="needs an executable script")
def test_wait_for_session_times_out_with_a_useful_hint(devtools: str, tmp_path: Path) -> None:
    port = devtools.rsplit(":", 1)[1]
    chrome = tmp_path / "fake-chrome"
    chrome.write_text(
        f"#!{sys.executable}\nimport sys, time, pathlib\n"
        "profile = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--user-data-dir='))\n"
        f"pathlib.Path(profile, 'DevToolsActivePort').write_text('{port}\\n/x')\ntime.sleep(60)\n"
    )
    chrome.chmod(0o755)
    with pytest.raises(SetupError) as info:
        browser.wait_for_session(
            "https://example.progeta.com",
            tmp_path / "profile",
            headless=True,
            timeout=0.5,
            verify=lambda _v: False,
            chrome=str(chrome),
            poll=0.1,
        )
    assert info.value.reason == "loginTimeout" and "auth login --browser" in str(info.value.hint)


@pytest.mark.skipif(sys.platform == "win32", reason="needs an executable script")
def test_chrome_that_exits_is_reported(tmp_path: Path) -> None:
    chrome = tmp_path / "dead-chrome"
    chrome.write_text(f"#!{sys.executable}\nraise SystemExit(1)\n")
    chrome.chmod(0o755)
    with pytest.raises(ProgetaError) as info:
        browser.wait_for_session(
            "https://example.progeta.com",
            tmp_path / "profile",
            headless=False,
            timeout=5,
            verify=lambda _v: False,
            chrome=str(chrome),
        )
    assert info.value.reason == "browserExited"
