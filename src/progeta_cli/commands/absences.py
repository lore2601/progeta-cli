"""``progeta absences``: vacation and leave balances, requests, and new requests."""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Any

import click

from progeta_cli import holidays, validation, views
from progeta_cli.client import Progeta
from progeta_cli.commands._common import pass_app, write_options
from progeta_cli.context import AppContext
from progeta_cli.errors import UpstreamError, ValidationError
from progeta_cli.htmlutil import form_fields, parse_html

HOUR_START = range(9, 18)
HOUR_END = range(9, 19)


@click.group("absences")
def group() -> None:
    """Vacation (ferie) and leave (permessi): balances, your requests, new requests."""


@group.command("balance")
@pass_app
def balance(app: AppContext) -> None:
    """Remaining vacation, leave and objective hours.

    The numbers are projected to 31 December net of what is already planned (Progeta's own
    wording); for exact figures to date, the payslip is the reference.
    """
    html = app.with_session(lambda api: api.holidays_html(show_approved=False))
    values = holidays.parse_balances(html)
    app.printer.item(
        {
            "vacationHours": values.get("vacation"),
            "leaveHours": values.get("leave"),
            "objectiveHours": values.get("objective"),
            "asOf": app.today().isoformat(),
            "note": "Projected to 31 Dec, net of planned absences.",
        }
    )


@group.command("list")
@click.option(
    "--approved/--pending", "approved", default=True, help="Include approved requests (default)."
)
@click.option(
    "-n",
    "--limit",
    type=click.IntRange(min=1),
    default=20,
    show_default=True,
    help="Most recent requests to show (Progeta lists them newest first).",
)
@pass_app
def list_(app: AppContext, approved: bool, limit: int) -> None:
    """Your absence requests, with their status (newest first)."""
    html = app.with_session(lambda api: api.holidays_html(show_approved=approved))
    rows = holidays.parse_requests(html)
    if not approved:
        rows = [r for r in rows if "approvat" not in r.get("status", "").lower()]
    app.printer.items(rows[:limit], views.ABSENCES, kind="requests", more=len(rows) > limit)


@group.command("team")
@click.option("--from", "start", default="today", show_default=True, metavar="DATE")
@click.option("--to", "end", default=None, metavar="DATE", help="Default: 30 days after --from.")
@click.option("--on", "on", default=None, metavar="DATE", help="Who is off on this one day.")
@click.option(
    "-u",
    "--user",
    "users",
    multiple=True,
    metavar="TEXT",
    help="Only people whose name contains TEXT (accent-insensitive). Repeatable.",
)
@click.option("--status", type=click.Choice(["planned", "requested"]), default=None)
@pass_app
def team(
    app: AppContext,
    start: str,
    end: str | None,
    on: str | None,
    users: tuple[str, ...],
    status: str | None,
) -> None:
    """Absences of your colleagues, from the company holiday plan (what the site shows you).

    \b
    `planned` = on the plan; `requested` = still waiting for approval. Hours are as the
    plan displays them. Names are matched on the text you pass with --user. The plan lists
    everybody you are allowed to see (hundreds of rows): prefer --user or a short range.
    """
    today = app.today()
    if on:
        first = last = validation.parse_date(on, today=today)
    else:
        first = validation.parse_date(start, today=today)
        last = validation.parse_date(end, today=today) if end else first + timedelta(days=30)
    if last < first:
        raise ValidationError("--to is before --from")
    if (last - first).days > 366:
        raise ValidationError("Range too long", hint="Ask for at most a year.")
    html = app.with_session(lambda api: api.team_html(first, last))
    wanted = [holidays.fold(u) for u in users]
    items = [
        p
        for p in holidays.parse_team(html, first)
        if (not wanted or any(w in holidays.fold(p["name"]) for w in wanted))
        and (status is None or p["status"] == status)
        and p["to"] >= first.isoformat()
        and p["from"] <= last.isoformat()
    ]
    items.sort(key=lambda i: (i["from"], i["name"]))
    app.printer.items(
        items,
        views.TEAM,
        kind="absences",
        extra={
            "from": first.isoformat(),
            "to": last.isoformat(),
            "people": len({i["name"] for i in items}),
        },
    )


@group.command("types")
@pass_app
def types(app: AppContext) -> None:
    """Absence types of your company, with the id Progeta uses (read from the request form)."""
    items = holidays.parse_absence_types(app.with_session(lambda api: api.absence_form_html()))
    app.printer.items(items, views.ABSENCE_TYPES, kind="types")


def _periods(start: date, end: date, t_start: time, t_end: time) -> dict[str, str]:
    if end < start:
        raise ValidationError("--to is before --from")
    if (
        t_start.hour not in HOUR_START
        or t_end.hour not in HOUR_END
        or (t_end.hour == 18 and t_end.minute)
    ):
        raise ValidationError(
            "Times out of range",
            hint="Progeta accepts start 09:00-17:45 and end 09:00-18:00, in quarter hours.",
        )
    prefix = "form_data[richiesta_dettagli][periodo][0]"
    return {
        f"{prefix}[giorno_inizio]": start.strftime("%d/%m/%Y"),
        f"{prefix}[ore_inizio]": str(t_start.hour),
        f"{prefix}[minuti_inizio]": f"{t_start.minute:02d}",
        f"{prefix}[giorno_fine]": end.strftime("%d/%m/%Y"),
        f"{prefix}[ore_fine]": str(t_end.hour),
        f"{prefix}[minuti_fine]": f"{t_end.minute:02d}",
    }


@group.command("request")
@click.argument("kind", metavar="TYPE")
@click.option("--from", "start", required=True, metavar="DATE", help="First day.")
@click.option("--to", "end", default=None, metavar="DATE", help="Last day (default: same day).")
@click.option("--from-time", default="09:00", show_default=True, metavar="HH:MM")
@click.option("--to-time", default="18:00", show_default=True, metavar="HH:MM")
@write_options
@pass_app
def request(
    app: AppContext,
    kind: str,
    start: str,
    end: str | None,
    from_time: str,
    to_time: str,
    yes: bool,
    dry_run: bool,
) -> None:
    """Request vacation or leave (EXPERIMENTAL: the submit endpoint is not fully verified).

    \b
    TYPE is a name or id from `progeta absences types` (e.g. ferie, permesso): the exact
    label, or words that single one out.
    The default is a full day, 09:00-18:00. Nothing is sent without --yes (or an
    interactive confirmation); use --dry-run to preview. Your manager still approves it.
    Verify the outcome with `progeta absences list --pending`.
    """
    today = app.today()
    form_html = app.with_session(lambda api: api.absence_form_html())
    chosen = holidays.match_absence_type(kind, holidays.parse_absence_types(form_html))
    voce, label = chosen["voceid"], chosen["label"]
    first = validation.parse_date(start, today=today)
    last = validation.parse_date(end, today=today) if end else first
    fields = {
        "form_data[voceid]": str(voce),
        **_periods(first, last, validation.parse_clock(from_time), validation.parse_clock(to_time)),
    }
    summary = f"Request '{label}' from {first:%d/%m/%Y} {from_time} to {last:%d/%m/%Y} {to_time}"
    if not app.guard_write(
        action="absences.request", request=fields, yes=yes, dry_run=dry_run, summary=summary
    ):
        return

    def send(api: Progeta) -> dict[str, Any]:
        defaults = form_fields(parse_html(form_html))
        body = {**defaults, **fields, "OK": "OK"}
        response = api.submit_absence(body)
        if response.status_code >= 400:
            raise UpstreamError(
                f"Progeta refused the request (HTTP {response.status_code})",
                http_status=response.status_code,
            )
        return {
            "submitted": True,
            "type": label,
            "from": first.isoformat(),
            "to": last.isoformat(),
            "httpStatus": response.status_code,
            "next": "Check `progeta absences list --pending`: the endpoint's answer is not parsed.",
        }

    app.printer.item(app.with_session(send))
