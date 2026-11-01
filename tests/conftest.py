"""Shared fixtures. Unit tests never touch the network: HTTP is mocked with ``responses``."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import responses

from progeta_cli import cli
from progeta_cli.http import Http

FIXTURES = Path(__file__).parent / "fixtures"
ROME = ZoneInfo("Europe/Rome")
NOW = datetime(2026, 10, 28, 10, 0, tzinfo=ROME)
BASE = "https://example.progeta.com"
COOKIE = "abcdef0123456789abcdef0123"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name: str) -> Any:
    return json.loads(fixture_text(name))


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    for key in list(os.environ):
        if key.startswith("PROGETA_"):
            monkeypatch.delenv(key)
    values = {
        "PROGETA_CONFIG_DIR": str(tmp_path / "config"),
        "PROGETA_STATE_DIR": str(tmp_path / "state"),
        "PROGETA_BROWSER": "/nonexistent/chrome",
        "PROGETA_URL": BASE,
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return values


@pytest.fixture
def frozen(monkeypatch: pytest.MonkeyPatch) -> datetime:
    monkeypatch.setattr(cli, "rome_now", lambda: NOW)
    return NOW


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    original = Http.__init__

    def init(self: Http, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("sleep", lambda _seconds: None)
        original(self, *args, **kwargs)

    monkeypatch.setattr(Http, "__init__", init)


@pytest.fixture
def rsps() -> Any:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@dataclass
class Result:
    code: int
    out: str
    err: str

    @property
    def json(self) -> Any:
        return json.loads(self.out)

    @property
    def error(self) -> dict[str, Any]:
        return json.loads(self.err.strip().splitlines()[-1])["error"]


@pytest.fixture
def run(
    env: dict[str, str], frozen: datetime, capsys: pytest.CaptureFixture[str]
) -> Callable[..., Result]:
    def invoke(*args: str) -> Result:
        code = cli.run(list(args))
        captured = capsys.readouterr()
        return Result(code, captured.out, captured.err)

    return invoke


@pytest.fixture
def logged_in(env: dict[str, str]) -> dict[str, str]:
    """A stored cookie session."""
    path = Path(env["PROGETA_STATE_DIR"]) / "session.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps({"base_url": BASE, "method": "cookie", "cookie": COOKIE}), encoding="utf-8"
    )
    return env


@pytest.fixture
def progeta(rsps: responses.RequestsMock, logged_in: dict[str, str]) -> responses.RequestsMock:
    """A logged-in Progeta with October 2026 data."""
    rsps.add(responses.GET, BASE + "/user/ws/auth/loggeduser", json=fixture_json("loggeduser.json"))
    rsps.add(
        responses.GET,
        BASE + "/project/ws/timesheet/perioddata",
        json=fixture_json("perioddata.json"),
    )
    rsps.add(
        responses.GET,
        BASE + "/core/ws/time/get-days-by-month-range",
        json=fixture_json("days.json"),
    )
    rsps.add(
        responses.GET,
        BASE + "/project/ws/v2/timesheet/incomplete-timesheet",
        json=fixture_json("portlet.json"),
    )
    rsps.add(
        responses.GET, BASE + "/project/holidays_user", body=fixture_text("holidays_user.html")
    )
    rsps.add(
        responses.GET,
        BASE + "/project/extras/richiesta_ferie/new",
        body=fixture_text("absence_form.html"),
    )
    return rsps
