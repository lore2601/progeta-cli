"""Validation of every argument that ends up in a URL or a form (agents generate them)."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, time, timedelta

from progeta_cli.errors import ValidationError

MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def parse_date(value: str, *, today: date | None = None) -> date:
    """``today``, ``yesterday``, ``-3d``, ``YYYY-MM-DD`` or ``DD/MM/YYYY``."""
    text = value.strip().lower()
    base = today or date.today()
    if text == "today":
        return base
    if text == "yesterday":
        return base - timedelta(days=1)
    rel = re.fullmatch(r"-(\d{1,4})d", text)
    if rel:
        return base - timedelta(days=int(rel.group(1)))
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValidationError(
        f"Invalid date {value!r}", hint="Use YYYY-MM-DD, DD/MM/YYYY, today, yesterday or -7d."
    )


def parse_month(value: str | None, *, today: date) -> tuple[date, date]:
    """First and last day of ``YYYY-MM`` (default: the current month; ``prev`` = last month)."""
    if value is None or value.strip().lower() in {"current", "this"}:
        year, month = today.year, today.month
    elif value.strip().lower() in {"prev", "previous", "last"}:
        first = today.replace(day=1) - timedelta(days=1)
        year, month = first.year, first.month
    else:
        match = MONTH_RE.match(value.strip())
        if not match or not 1 <= int(match.group(2)) <= 12 or int(match.group(1)) < 2000:
            raise ValidationError(
                f"Invalid month {value!r}", hint="Use YYYY-MM, current or prev (e.g. 2026-10)."
            )
        year, month = int(match.group(1)), int(match.group(2))
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def parse_clock(value: str) -> time:
    """``9``, ``09:30``, ``0930`` in 24 hours, quarter-hours only."""
    text = value.strip().replace(".", ":")
    match = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?", text)
    if not match:
        raise ValidationError(f"Invalid time {value!r}", hint="Use HH:MM, e.g. 09:00 or 14:30.")
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    if hour > 23 or minute > 59:
        raise ValidationError(f"Invalid time {value!r}")
    if minute % 15:
        raise ValidationError(
            f"Invalid time {value!r}", hint="Progeta only accepts quarter hours (00, 15, 30, 45)."
        )
    return time(hour, minute)


def cookie_value(value: str) -> str:
    """A ``PHPSESSID`` value (or ``PHPSESSID=value``): letters, digits, ``,-`` only."""
    text = value.strip().removeprefix("PHPSESSID=").split(";")[0].strip()
    if not re.fullmatch(r"[A-Za-z0-9,\-]{8,128}", text):
        raise ValidationError(
            "That does not look like a PHPSESSID value",
            hint="Copy only the value of the PHPSESSID cookie from your browser.",
        )
    return text


def token_value(value: str) -> str:
    text = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9._~+/=\-]{8,2048}", text):
        raise ValidationError("That does not look like an access token")
    return text
