"""Table columns for each kind of result."""

from __future__ import annotations

from progeta_cli.output import Column, col

DAYS: list[Column] = [
    col("date", "date"),
    col("weekday", "weekday"),
    col("hours", "hours"),
    col("missing", "missing"),
]
ENTRIES: list[Column] = [
    col("date", "date"),
    col("hours", "hours"),
    col("customer", "customer", 22),
    col("project", "project", 26),
    col("order", "order", 26),
    col("activity", "activity", 22),
    col("where", "location", 14),
]
ABSENCES: list[Column] = [
    col("type", "type", 34),
    col("from", "from"),
    col("from h", "fromTime"),
    col("to", "to"),
    col("to h", "toTime"),
    col("status", "status", 16),
    col("approved by", "approvedBy", 22),
]
ABSENCE_TYPES: list[Column] = [col("voceid", "voceid"), col("label", "label", 70)]
TEAM: list[Column] = [
    col("name", "name", 30),
    col("from", "from"),
    col("to", "to"),
    col("hours", "hours"),
    col("status", "status"),
    col("part", "part"),
]
DOCTOR: list[Column] = [col("check", "check"), col("ok", "ok"), col("detail", "detail", 80)]
