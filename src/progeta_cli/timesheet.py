"""Hours arithmetic: totals, working days, what is missing. Pure functions, no network."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from progeta_cli.errors import UpstreamError


def _hours(row: dict[str, Any]) -> float:
    try:
        return float(row.get("hours") or 0)
    except (TypeError, ValueError):
        return 0.0


def is_absence(row: dict[str, Any]) -> bool:
    """Absences are hours on the "ASSENZE" order (or without a work location type)."""
    order = str(row.get("order_name") or "").upper()
    return "ASSENZ" in order or (row.get("type_name") is None and "ASSENZ" in order)


def per_day(rows: list[dict[str, Any]]) -> dict[str, float]:
    totals: dict[str, float] = defaultdict(float)
    for row in rows:
        day = str(row.get("date") or "")[:10]
        if day:
            totals[day] += _hours(row)
    return {d: round(h, 2) for d, h in sorted(totals.items())}


def weekdays(start: date, end: date) -> list[date]:
    days = []
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def working_days_count(info: dict[str, Any], start: date, end: date) -> tuple[int, bool]:
    """Working days of the range from Progeta's calendar; falls back to Monday-Friday.

    Returns ``(count, from_calendar)``. The fallback ignores public holidays.
    """
    total = 0
    for _key, value in info.items():
        if isinstance(value, dict) and "working_days_count" in value:
            try:
                total += int(value["working_days_count"])
            except (TypeError, ValueError) as exc:
                raise UpstreamError(
                    "Unexpected working-days answer", reason="unexpectedResponse"
                ) from exc
    if total:
        return total, True
    return len(weekdays(start, end)), False


def month_report(
    rows: list[dict[str, Any]],
    days_info: dict[str, Any] | None,
    start: date,
    end: date,
    *,
    today: date,
    daily_hours: float = 8.0,
) -> dict[str, Any]:
    """Totals of a month and the balance against ``working days * daily_hours``."""
    # `is_active` describes the order/activity, not the entry: every registered row counts.
    active = rows
    total = round(sum(_hours(r) for r in active), 2)
    absences = round(sum(_hours(r) for r in active if is_absence(r)), 2)
    days = per_day(active)
    if days_info:
        count, from_calendar = working_days_count(days_info, start, end)
    else:
        count, from_calendar = len(weekdays(start, end)), False
    expected = round(count * daily_hours, 2)
    # Days still to come are not "missing" yet.
    elapsed = list(weekdays(start, min(end, today)))
    short = [
        {
            "date": d.isoformat(),
            "hours": days.get(d.isoformat(), 0.0),
            "missing": round(daily_hours - days.get(d.isoformat(), 0.0), 2),
        }
        for d in elapsed
        if days.get(d.isoformat(), 0.0) < daily_hours
    ]
    weekday_total = len(weekdays(start, end))
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "workedHours": round(total - absences, 2),
        "absenceHours": absences,
        "totalHours": total,
        "workingDays": count,
        "expectedHours": expected,
        "balanceHours": round(total - expected, 2),
        "missingHours": round(max(expected - total, 0.0), 2),
        "calendar": "progeta" if from_calendar else "monday-friday",
        "holidaysInMonth": max(weekday_total - count, 0) if from_calendar else None,
        "daysShort": short,
        "rejectedEntries": sum(1 for r in rows if r.get("is_rejected")),
    }
