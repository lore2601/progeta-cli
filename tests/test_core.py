"""Pure logic: validation, hours arithmetic, HTML parsers."""

from __future__ import annotations

from datetime import date

import pytest

from progeta_cli import holidays, timesheet, validation
from progeta_cli.errors import UpstreamError, ValidationError

from .conftest import fixture_json, fixture_text


def test_parse_month() -> None:
    today = date(2026, 11, 1)
    assert validation.parse_month(None, today=today) == (date(2026, 11, 1), date(2026, 11, 30))
    assert validation.parse_month("prev", today=today) == (date(2026, 10, 1), date(2026, 10, 31))
    assert validation.parse_month("2028-02", today=today)[1] == date(2028, 2, 29)
    for bad in ("2026-13", "26-10", "ottobre", "1999-01"):
        with pytest.raises(ValidationError):
            validation.parse_month(bad, today=today)


def test_parse_date_and_clock() -> None:
    today = date(2026, 10, 28)
    assert validation.parse_date("24/12/2026", today=today) == date(2026, 12, 24)
    assert validation.parse_date("-7d", today=today) == date(2026, 10, 21)
    assert validation.parse_date("yesterday", today=today) == date(2026, 10, 27)
    with pytest.raises(ValidationError):
        validation.parse_date("domani", today=today)
    assert validation.parse_clock("9").hour == 9
    assert validation.parse_clock("14:30").minute == 30
    for bad in ("25:00", "9:10", "abc"):
        with pytest.raises(ValidationError):
            validation.parse_clock(bad)


def test_absence_types_come_from_the_form_and_match_forgivingly() -> None:
    types = holidays.parse_absence_types(fixture_text("absence_form.html"))
    assert [t["voceid"] for t in types] == [101, 102, 103, 104, 105]
    assert holidays.match_absence_type("Ferie", types)["voceid"] == 101
    assert holidays.match_absence_type("permesso", types)["voceid"] == 102  # not "Permessi ..."
    assert holidays.match_absence_type("103", types)["label"] == "Malattia"
    assert holidays.match_absence_type("non-retribuiti", types)["voceid"] == 105
    assert holidays.match_absence_type("studio", types)["voceid"] == 104
    with pytest.raises(ValidationError) as ambiguous:
        holidays.match_absence_type("permessi", types)
    assert ambiguous.value.reason == "ambiguous"
    for bad in ("vacanza", " "):
        with pytest.raises(ValidationError):
            holidays.match_absence_type(bad, types)
    with pytest.raises(UpstreamError):
        holidays.parse_absence_types("<html></html>")


def test_secrets_are_validated() -> None:
    assert validation.cookie_value("PHPSESSID=abcdef0123456789;") == "abcdef0123456789"
    for bad in ("short", "has space in it 123456", "a;b;c" * 5):
        with pytest.raises(ValidationError):
            validation.cookie_value(bad)
    with pytest.raises(ValidationError):
        validation.token_value("bad token!")


def test_month_report_matches_the_calendar() -> None:
    rows = fixture_json("perioddata.json")["data"]["hours"]
    for row in rows:
        row["is_active"] = False  # real Progeta flags entries like this; they still count
    info = fixture_json("days.json")["data"]
    report = timesheet.month_report(
        rows, info, date(2026, 10, 1), date(2026, 10, 31), today=date(2026, 10, 28)
    )
    assert report["workingDays"] == 22 and report["expectedHours"] == 176
    assert report["absenceHours"] == 8
    assert report["totalHours"] == report["workedHours"] + 8
    assert report["balanceHours"] == pytest.approx(report["totalHours"] - 176)
    short = {d["date"]: d["missing"] for d in report["daysShort"]}
    assert short["2026-10-13"] == 4 and short["2026-10-16"] == 0.5
    assert "2026-10-15" not in short  # the absence fills the day
    assert "2026-10-29" not in short  # still to come


def test_month_report_falls_back_to_weekdays() -> None:
    report = timesheet.month_report(
        [], None, date(2026, 10, 1), date(2026, 10, 31), today=date(2026, 10, 31)
    )
    assert report["calendar"] == "monday-friday" and report["workingDays"] == 22
    assert report["holidaysInMonth"] is None


def test_parse_balances_and_requests() -> None:
    html = fixture_text("holidays_user.html")
    assert holidays.parse_balances(html) == {"vacation": 52.5, "leave": 120.25, "objective": 40.0}
    rows = holidays.parse_requests(html)
    assert [r["type"] for r in rows] == ["FERIE", "PERMESSO"]
    assert rows[1]["status"] == "In attesa" and rows[0]["approvedBy"] == "Anna Bianchi"
    assert holidays.parse_requests("<html></html>") == []
    with pytest.raises(UpstreamError):
        holidays.parse_balances("<html><body>nothing</body></html>")
    assert holidays.to_hours("1.234,50 Ore") == 1234.5


def test_parse_team_merges_contiguous_cells_and_finds_half_days() -> None:
    items = holidays.parse_team(fixture_text("team_holidays.html"), date(2026, 11, 2))
    by_name = {(i["name"], i["status"]): i for i in items}
    rossi = by_name[("Rossi Mario", "planned")]
    assert (rossi["from"], rossi["to"], rossi["hours"], rossi["part"]) == (
        "2026-11-02",
        "2026-11-03",
        16.0,
        None,
    )
    requested = by_name[("Rossi Mario", "requested")]
    assert requested["from"] == requested["to"] == "2026-11-05" and requested["hours"] == 4.0
    bianchi = by_name[("Bianchi Anna", "planned")]
    assert bianchi["from"] == "2026-11-03" and bianchi["part"] == "afternoon"
    assert by_name[("D'Àngelo Zoe", "planned")]["from"] == "2026-11-04"
    assert holidays.fold("D'Àngelo") == "d'angelo"
    with pytest.raises(UpstreamError):
        holidays.parse_team("<html></html>", date(2026, 11, 2))
