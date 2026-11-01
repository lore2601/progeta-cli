"""``progeta timesheet``: hours worked, hours missing, per day and per entry."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import click

from progeta_cli import timesheet as calc
from progeta_cli import validation, views
from progeta_cli.client import Progeta
from progeta_cli.commands._common import pass_app
from progeta_cli.context import AppContext
from progeta_cli.errors import ProgetaError, ValidationError

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@click.group("timesheet")
def group() -> None:
    """Read your timesheet: monthly balance, missing hours, days and entries."""


def _range(
    app: AppContext, month: str | None, start: str | None, end: str | None
) -> tuple[date, date]:
    if month and (start or end):
        raise ValidationError("Use either --month or --from/--to, not both")
    today = app.today()
    if start or end:
        first = validation.parse_date(start, today=today) if start else today.replace(day=1)
        last = validation.parse_date(end, today=today) if end else today
        if last < first:
            raise ValidationError("--to is before --from")
        if (last - first).days > 400:
            raise ValidationError("Range too long", hint="Ask for at most about a year.")
        return first, last
    return validation.parse_month(month, today=today)


def _month_report(app: AppContext, api: Progeta, first: date, last: date) -> dict[str, Any]:
    rows = api.hours(first, last)
    try:
        days_info: dict[str, Any] | None = api.working_days(first, last)
    except ProgetaError:
        days_info = None  # fall back to Monday-Friday and say so
    report = calc.month_report(
        rows, days_info, first, last, today=app.today(), daily_hours=app.config.daily_hours
    )
    if app.raw:
        report["entries"] = rows
    return report


@group.command("month")
@click.option("-m", "--month", default=None, metavar="YYYY-MM", help="Month (default: current).")
@click.option(
    "--portlet/--no-portlet",
    default=True,
    help="Also read the homepage 'Ore ancora da consuntivare' figure (current month only).",
)
@pass_app
def month(app: AppContext, month: str | None, portlet: bool) -> None:
    """Hours worked in a month against what is expected, and what is missing.

    Expected hours = working days (from Progeta's calendar) x daily hours (8).
    `balanceHours` is net: overtime on some days offsets short days.
    `portletHours` is Progeta's own "hours still to report", which only adds up the short days.
    """
    first, last = validation.parse_month(month, today=app.today())

    def work(api: Progeta) -> dict[str, Any]:
        report = _month_report(app, api, first, last)
        if portlet and first.replace(day=1) == app.today().replace(day=1):
            report["portletHours"] = api.hours_to_report()
        return report

    app.printer.item(app.with_session(work))


@group.command("missing")
@click.option("-m", "--month", default=None, metavar="YYYY-MM", help="Month (default: current).")
@pass_app
def missing(app: AppContext, month: str | None) -> None:
    """Days of the month (up to today) with fewer hours than expected."""
    first, last = validation.parse_month(month, today=app.today())
    report = app.with_session(lambda api: _month_report(app, api, first, last))
    items = [
        {**d, "weekday": WEEKDAYS[date.fromisoformat(d["date"]).weekday()]}
        for d in report["daysShort"]
    ]
    app.printer.items(
        items,
        views.DAYS,
        kind="days",
        extra={
            "missingHours": report["missingHours"],
            "balanceHours": report["balanceHours"],
            "calendar": report["calendar"],
        },
    )


@group.command("days")
@click.option("-m", "--month", default=None, metavar="YYYY-MM")
@click.option(
    "--from", "start", default=None, metavar="DATE", help="Start (default: 1st of month)."
)
@click.option("--to", "end", default=None, metavar="DATE", help="End (default: today).")
@pass_app
def days(app: AppContext, month: str | None, start: str | None, end: str | None) -> None:
    """Hours per day, including days with nothing registered (working days only)."""
    first, last = _range(app, month, start, end)
    rows = app.with_session(lambda api: api.hours(first, last))
    totals = calc.per_day(rows)
    items = []
    cursor = first
    while cursor <= last:
        iso = cursor.isoformat()
        if cursor.weekday() < 5 or iso in totals:
            hours = totals.get(iso, 0.0)
            items.append(
                {
                    "date": iso,
                    "weekday": WEEKDAYS[cursor.weekday()],
                    "hours": hours,
                    "missing": round(max(app.config.daily_hours - hours, 0.0), 2)
                    if cursor <= app.today() and cursor.weekday() < 5
                    else 0.0,
                }
            )
        cursor += timedelta(days=1)
    app.printer.items(items, views.DAYS, kind="days", extra={"totalHours": sum(totals.values())})


@group.command("entries")
@click.option("-m", "--month", default=None, metavar="YYYY-MM")
@click.option("--from", "start", default=None, metavar="DATE")
@click.option("--to", "end", default=None, metavar="DATE")
@pass_app
def entries(app: AppContext, month: str | None, start: str | None, end: str | None) -> None:
    """Every registered entry: day, hours, customer, project, order, activity."""
    first, last = _range(app, month, start, end)
    rows = app.with_session(lambda api: api.hours(first, last))
    items = []
    for row in rows:
        item: dict[str, Any] = {
            "date": str(row.get("date") or "")[:10],
            "hours": row.get("hours"),
            "customer": row.get("customer_name"),
            "project": row.get("prj_name"),
            "order": row.get("order_name"),
            "activity": row.get("activity_name"),
            "location": row.get("type_name"),
            "details": row.get("details"),
            "rejected": bool(row.get("is_rejected")),
        }
        if app.raw:
            item["raw"] = row
        items.append(item)
    items.sort(key=lambda i: (i["date"], str(i["order"])))
    app.printer.items(items, views.ENTRIES, kind="entries", extra={"totalHours": calc_sum(rows)})


def calc_sum(rows: list[dict[str, Any]]) -> float:
    return round(sum(float(r.get("hours") or 0) for r in rows), 2)
