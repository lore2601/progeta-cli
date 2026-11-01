"""``progeta doctor``: is the login valid and is Progeta answering as expected?"""

from __future__ import annotations

from collections.abc import Callable

import click

from progeta_cli import auth, browser, holidays
from progeta_cli import config as cfg
from progeta_cli.client import Progeta
from progeta_cli.commands._common import pass_app
from progeta_cli.context import AppContext
from progeta_cli.errors import ProgetaError
from progeta_cli.http import Http
from progeta_cli.views import DOCTOR


def _run(name: str, fn: Callable[[], str]) -> dict[str, object]:
    try:
        return {"check": name, "ok": True, "detail": fn()}
    except ProgetaError as exc:
        return {"check": name, "ok": False, "detail": exc.message}


@click.command("doctor")
@click.option("--offline", is_flag=True, help="Only check local files, do not touch the network.")
@pass_app
def group(app: AppContext, offline: bool) -> None:
    """Check the local setup and, unless --offline, the login and every page the CLI reads."""
    checks: list[dict[str, object]] = []
    session = app.store.load()
    checks.append(
        {
            "check": "local: session",
            "ok": session is not None,
            "detail": f"{session.method} login at {app.store.path}"
            if session
            else "not logged in: run `progeta auth login --token`",
        }
    )

    def chrome() -> str:
        return browser.find_chrome(dict(app.env))

    checks.append(_run("local: chrome (for login/renewal)", chrome))
    checks.append(
        {
            "check": "local: browser profile",
            "ok": auth.can_renew(app.env),
            "detail": str(cfg.browser_profile_dir(app.env))
            if auth.can_renew(app.env)
            else "none: silent renewal needs `progeta auth login --browser` once",
        }
    )
    if not offline and session is not None:
        api = Progeta(Http(session, retries=1))
        checks.append(
            _run(
                "session alive",
                lambda: "logged in" if api.is_logged_in() else _raise("Progeta says logged out"),
            )
        )
        if checks[-1]["ok"]:
            from datetime import date

            today = app.today()
            first = today.replace(day=1)
            checks.append(
                _run("timesheet", lambda: f"{len(api.hours(first, today))} entries this month")
            )
            checks.append(
                _run(
                    "working days",
                    lambda: f"{len(api.working_days(first, date(today.year, 12, 31)))} months",
                )
            )
            checks.append(
                _run(
                    "absences page",
                    lambda: f"balances: {sorted(holidays.parse_balances(api.holidays_html()))}",
                )
            )
    ok = all(bool(c["ok"]) for c in checks if not str(c["check"]).startswith("local: chrome"))
    app.printer.items(checks, DOCTOR, kind="checks", extra={"ok": ok})


def _raise(message: str) -> str:
    raise ProgetaError(message)
