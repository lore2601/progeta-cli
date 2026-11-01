"""End-to-end tests of the commands, with Progeta mocked."""

from __future__ import annotations

import io
import json
import stat
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import responses

from progeta_cli import __version__

from .conftest import BASE, COOKIE, Result, fixture_json, fixture_text

Run = Callable[..., Result]


def test_version_and_help(run: Run) -> None:
    assert run("--version").out.strip() == f"progeta, version {__version__}"
    result = run("--help")
    assert result.code == 0 and "timesheet" in result.out and "absences" in result.out


def test_usage_errors_are_json_exit_3(run: Run) -> None:
    result = run("absences", "request")
    assert result.code == 3 and result.error["reason"] == "invalidArgument"


def test_not_logged_in_is_exit_2(run: Run) -> None:
    result = run("timesheet", "month")
    assert result.code == 2 and result.error["reason"] == "notLoggedIn"
    assert "auth login" in result.error["hint"]


# ------------------------------------------------------------------------ timesheet


def test_month(run: Run, progeta: responses.RequestsMock) -> None:
    result = run("-f", "json", "timesheet", "month")
    assert result.code == 0, result.err
    data = result.json
    assert data["workingDays"] == 22 and data["expectedHours"] == 176
    assert data["portletHours"] == 4.5
    assert data["calendar"] == "progeta"
    sent = next(c.request for c in progeta.calls if "perioddata" in c.request.url)
    assert "date_from=2026-10-01" in sent.url and "date_to=2026-10-31" in sent.url
    assert COOKIE in sent.headers["Cookie"]


def test_month_other_month_skips_portlet(run: Run, progeta: responses.RequestsMock) -> None:
    data = run("-f", "json", "timesheet", "month", "-m", "2026-09").json
    assert "portletHours" not in data and data["from"] == "2026-09-01"
    assert not [c for c in progeta.calls if "incomplete-timesheet" in c.request.url]


def test_month_survives_missing_calendar(run: Run, progeta: responses.RequestsMock) -> None:
    progeta.replace(responses.GET, BASE + "/core/ws/time/get-days-by-month-range", status=500)
    data = run("-f", "json", "timesheet", "month", "--no-portlet").json
    assert data["calendar"] == "monday-friday"


def test_missing_and_days(run: Run, progeta: responses.RequestsMock) -> None:
    result = run("-f", "json", "timesheet", "missing")
    days = {d["date"]: d for d in result.json["days"]}
    assert days["2026-10-13"]["missing"] == 4 and days["2026-10-13"]["weekday"] == "Tue"
    assert result.json["missingHours"] >= 0
    listing = run("-f", "json", "timesheet", "days", "--from", "2026-10-12", "--to", "2026-10-14")
    assert [d["date"] for d in listing.json["days"]] == ["2026-10-12", "2026-10-13", "2026-10-14"]


def test_entries_and_bad_range(run: Run, progeta: responses.RequestsMock) -> None:
    result = run("-f", "json", "timesheet", "entries", "--from", "2026-10-14", "--to", "2026-10-14")
    assert result.json["entries"][0]["customer"] == "Cliente Uno"
    bad = run("timesheet", "days", "--from", "2026-10-14", "--to", "2026-10-01")
    assert bad.code == 3
    both = run("timesheet", "days", "-m", "2026-10", "--from", "2026-10-01")
    assert both.code == 3


def test_expired_session_is_reported(run: Run, progeta: responses.RequestsMock) -> None:
    progeta.replace(
        responses.GET, BASE + "/user/ws/auth/loggeduser", json=fixture_json("loggedout.json")
    )
    result = run("timesheet", "month")
    assert result.code == 2 and result.error["reason"] == "sessionExpired"


def test_redirect_to_saml_is_session_expired(run: Run, progeta: responses.RequestsMock) -> None:
    progeta.replace(
        responses.GET,
        BASE + "/project/ws/timesheet/perioddata",
        status=302,
        headers={"Location": BASE + "/saml/sso"},
    )
    result = run("timesheet", "month")
    assert result.code == 2 and result.error["reason"] == "sessionExpired"


def test_html_instead_of_json_is_unexpected(run: Run, progeta: responses.RequestsMock) -> None:
    progeta.replace(
        responses.GET, BASE + "/project/ws/timesheet/perioddata", body="<html>boh</html>"
    )
    result = run("timesheet", "month")
    assert result.code == 1 and result.error["reason"] == "unexpectedResponse"


# ------------------------------------------------------------------------ absences


def test_balance_and_list(run: Run, progeta: responses.RequestsMock) -> None:
    balance = run("-f", "json", "absences", "balance").json
    assert balance["vacationHours"] == 52.5 and balance["leaveHours"] == 120.25
    listing = run("-f", "json", "absences", "list").json["requests"]
    assert [r["type"] for r in listing] == ["FERIE", "PERMESSO"]
    pending = run("-f", "json", "absences", "list", "--pending").json["requests"]
    assert [r["status"] for r in pending] == ["In attesa"]
    assert len(run("-f", "json", "absences", "list", "-n", "1").json["requests"]) == 1
    table = run("-f", "table", "absences", "list")
    assert "In attesa" in table.out


def test_team(run: Run, progeta: responses.RequestsMock) -> None:
    progeta.add(responses.GET, BASE + "/project/holidays", body=fixture_text("team_holidays.html"))
    result = run("-f", "json", "absences", "team", "--from", "2026-11-02", "--to", "2026-11-05")
    assert result.code == 0, result.err
    assert result.json["people"] == 3 and len(result.json["absences"]) == 4
    sent = next(c.request for c in progeta.calls if "/project/holidays?" in c.request.url)
    assert "date_from_ita%5D=02%2F11%2F2026" in sent.url
    filtered = run(
        "-f",
        "json",
        "absences",
        "team",
        "--from",
        "2026-11-02",
        "--to",
        "2026-11-05",
        "-u",
        "angelo",
    )
    assert [a["name"] for a in filtered.json["absences"]] == ["D'Àngelo Zoe"]
    pending = run(
        "-f",
        "json",
        "absences",
        "team",
        "--from",
        "2026-11-02",
        "--to",
        "2026-11-05",
        "--status",
        "requested",
    )
    assert [a["status"] for a in pending.json["absences"]] == ["requested"]
    run("-f", "json", "absences", "team", "--on", "2026-11-04")
    last = next(c.request for c in reversed(progeta.calls) if "/project/holidays?" in c.request.url)
    assert (
        "date_from_ita%5D=04%2F11%2F2026" in last.url
        and "date_to_ita%5D=04%2F11%2F2026" in last.url
    )
    assert run("absences", "team", "--from", "2026-11-05", "--to", "2026-11-01").code == 3


def test_types(run: Run, progeta: responses.RequestsMock) -> None:
    labels = [t["label"] for t in run("-f", "json", "absences", "types").json["types"]]
    assert "FERIE" in labels and "PERMESSO" in labels


def test_request_dry_run_sends_nothing(run: Run, progeta: responses.RequestsMock) -> None:
    result = run("absences", "request", "ferie", "--from", "2026-12-24", "--dry-run")
    assert result.code == 0
    req = result.json["request"]
    assert req["form_data[voceid]"] == "101"
    assert req["form_data[richiesta_dettagli][periodo][0][giorno_inizio]"] == "24/12/2026"
    assert req["form_data[richiesta_dettagli][periodo][0][ore_fine]"] == "18"
    assert not [c for c in progeta.calls if c.request.method == "POST"]


def test_request_needs_yes_when_not_a_tty(run: Run, progeta: responses.RequestsMock) -> None:
    result = run("absences", "request", "ferie", "--from", "2026-12-24")
    assert result.code == 4 and result.error["reason"] == "confirmationRequired"
    assert not [c for c in progeta.calls if c.request.method == "POST"]


def test_request_with_yes_posts_the_form(run: Run, progeta: responses.RequestsMock) -> None:
    progeta.add(
        responses.GET,
        BASE + "/project/extras/richiesta_ferie/new",
        body=fixture_text("absence_form.html"),
    )
    progeta.add(responses.POST, BASE + "/project/extras/richiesta_ferie/insert/", body="ok")
    result = run(
        "absences", "request", "permesso", "--from", "2026-12-28", "--from-time", "14:00", "--yes"
    )
    assert result.code == 0, result.err
    post = next(c.request for c in progeta.calls if c.request.method == "POST")
    assert "form_token=abc123" in post.body and "OK=OK" in post.body
    assert "form_data%5Bvoceid%5D=102" in post.body
    assert "ore_inizio%5D=14" in post.body


def test_request_validation_and_read_only(
    run: Run, progeta: responses.RequestsMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run("absences", "request", "vacanza", "--from", "2026-12-24", "-y").code == 3
    assert (
        run("absences", "request", "ferie", "--from", "2026-12-24", "--to", "2026-12-01", "-y").code
        == 3
    )
    assert (
        run("absences", "request", "ferie", "--from", "2026-12-24", "--to-time", "19:00", "-y").code
        == 3
    )
    monkeypatch.setenv("PROGETA_READ_ONLY", "1")
    blocked = run("absences", "request", "ferie", "--from", "2026-12-24", "-y")
    assert blocked.code == 4 and blocked.error["reason"] == "readOnly"
    assert not [c for c in progeta.calls if c.request.method == "POST"]


# ------------------------------------------------------------------------ config, doctor, schema


def test_config(run: Run, env: dict[str, str]) -> None:
    shown = run("config", "show").json
    assert (
        shown["defaults"]["url"] == "https://example.progeta.com"
        and shown["defaults"]["dailyHours"] == 8
    )
    assert run("config", "init").code == 0
    assert run("config", "init").code == 3
    assert run("config", "init", "--force").code == 0


def test_url_is_required(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROGETA_URL")
    result = run("auth", "login", "--cookie")
    assert result.code == 2 and result.error["reason"] == "urlMissing"
    assert run("config", "show").code == 0


def test_base_url_is_restricted(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROGETA_URL", "https://evil.example.com")
    assert run("auth", "login", "--cookie").code == 3


def test_doctor(run: Run, progeta: responses.RequestsMock) -> None:
    result = run("-f", "json", "doctor")
    assert result.code == 0
    checks = {c["check"]: c["ok"] for c in result.json["checks"]}
    assert checks["session alive"] and checks["timesheet"] and checks["absences page"]
    offline = run("-f", "json", "doctor", "--offline")
    assert offline.json["checks"][0]["ok"] is True


def test_schema(run: Run) -> None:
    schema = run("schema").json
    commands = {c["command"] for c in schema["commands"]}
    assert {"progeta auth login", "progeta timesheet month", "progeta absences request"} <= commands
    assert run("schema", "timesheet month").json["command"] == "progeta timesheet month"
    assert run("schema", "nope").code == 3


# ------------------------------------------------------------------------ auth


def test_login_cookie_via_env_then_status_and_logout(
    run: Run, env: dict[str, str], rsps: responses.RequestsMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    rsps.add(responses.GET, BASE + "/user/ws/auth/loggeduser", json=fixture_json("loggeduser.json"))
    monkeypatch.setenv("PROGETA_SESSION_COOKIE", COOKIE)
    result = run("auth", "login", "--cookie")
    assert result.code == 0, result.err
    assert result.json["loggedIn"] and result.json["user"]["username"] == "mario.rossi"
    assert COOKIE not in result.out
    # With the env variable set, nothing secret is written to disk.
    assert not Path(env["PROGETA_STATE_DIR"], "session.json").exists()
    monkeypatch.delenv("PROGETA_SESSION_COOKIE")
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert run("auth", "login", "--cookie").code == 3  # empty stdin: refused, not hung
    monkeypatch.setattr("sys.stdin", io.StringIO(f"PHPSESSID={COOKIE}\n"))
    from_stdin = run("auth", "login", "--cookie")
    assert from_stdin.code == 0 and from_stdin.json["method"] == "cookie"
    assert COOKIE in Path(env["PROGETA_STATE_DIR"], "session.json").read_text()


def test_login_cookie_rejected(
    run: Run, env: dict[str, str], rsps: responses.RequestsMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    rsps.add(responses.GET, BASE + "/user/ws/auth/loggeduser", json=fixture_json("loggedout.json"))
    monkeypatch.setenv("PROGETA_SESSION_COOKIE", COOKIE)
    result = run("auth", "login", "--cookie")
    assert result.code == 2 and result.error["reason"] == "cookieRejected"


def test_login_needs_exactly_one_method(run: Run) -> None:
    assert run("auth", "login").code == 3
    assert run("auth", "login", "--cookie", "--token").code == 3


def test_status_never_prints_secrets(run: Run, progeta: responses.RequestsMock) -> None:
    result = run("-f", "json", "auth", "status")
    assert result.code == 0 and result.json["loggedIn"] is True
    assert COOKIE not in result.out and result.json["hasCookie"] is True
    offline = run("-f", "json", "auth", "status", "--offline").json
    assert offline["hasCookie"] is True and "loggedIn" not in offline


def test_session_file_permissions_and_logout(
    run: Run, env: dict[str, str], rsps: responses.RequestsMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from progeta_cli.session import Session, SessionStore

    store = SessionStore(env)
    store.save(Session(base_url=BASE, cookie=COOKIE))
    if sys.platform != "win32":  # no POSIX permission bits on Windows
        assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    out = run("auth", "logout").json
    assert out["removed"] is True and not store.path.exists()


def test_token_login_is_experimental(
    run: Run, env: dict[str, str], rsps: responses.RequestsMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    rsps.add(responses.GET, BASE + "/user/ws/auth/loggeduser", json=fixture_json("loggedout.json"))
    monkeypatch.setenv("PROGETA_TOKEN", "tok_0123456789abcdef")
    result = run("auth", "login", "--token", "--token-header", "x-api-key")
    assert result.code == 0 and result.json["loggedIn"] is False and "warning" in result.json
    sent = rsps.calls[0].request
    assert sent.headers["x-api-key"] == "tok_0123456789abcdef"


def test_whoami_and_service(run: Run, progeta: responses.RequestsMock) -> None:
    assert run("auth", "whoami").json["user"]["username"] == "mario.rossi"
    unit = run("auth", "service", "--interval", "300").json
    assert "auth keepalive --interval 300" in unit["unit"] and "systemctl" in unit["enable"]


def test_keepalive_once(run: Run, progeta: responses.RequestsMock) -> None:
    result = run("auth", "keepalive", "--once")
    assert result.code == 0
    assert json.loads(result.out.strip().splitlines()[-1])["alive"] is True


def test_keepalive_reports_dead_session(run: Run, progeta: responses.RequestsMock) -> None:
    progeta.replace(
        responses.GET, BASE + "/user/ws/auth/loggeduser", json=fixture_json("loggedout.json")
    )
    result = run("auth", "keepalive", "--once")
    assert result.code == 2
    entry = json.loads(result.out.strip().splitlines()[-1])
    assert entry["alive"] is False and "auth login --browser" in entry["hint"]
