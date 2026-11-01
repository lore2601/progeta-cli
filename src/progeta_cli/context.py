"""Shared state for commands: clock, session, authenticated client and the write guard."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cached_property
from typing import Any
from zoneinfo import ZoneInfo

import click

from progeta_cli import auth
from progeta_cli.client import Progeta
from progeta_cli.config import Config, Policy
from progeta_cli.errors import AuthError, ConfirmationRequired, ProgetaError
from progeta_cli.http import Http
from progeta_cli.output import Printer, info
from progeta_cli.session import SessionStore

ROME = ZoneInfo("Europe/Rome")


def rome_now() -> datetime:
    return datetime.now(ROME)


@dataclass
class AppContext:
    config: Config
    printer: Printer
    raw: bool = False
    debug: bool = False
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    clock: Callable[[], datetime] = rome_now

    @property
    def policy(self) -> Policy:
        return self.config.policy

    def now(self) -> datetime:
        return self.clock()

    def today(self) -> date:
        return self.now().date()

    @cached_property
    def store(self) -> SessionStore:
        return SessionStore(self.env)

    def http(self, retries: int = 2) -> Http:
        session = self.store.load()
        if session is None:
            raise AuthError(
                "Not logged in",
                hint="Run `progeta auth login --token` (see `progeta auth login --help`).",
            )
        return Http(session, retries=retries)

    def with_session(self, work: Callable[[Progeta], Any]) -> Any:
        """Run ``work`` with a logged-in client.

        If the session turns out to be expired and a browser profile exists, renew it headlessly
        once and retry; the new cookie (or a rotated one) is saved.
        """
        for attempt in (1, 2):
            http = self.http()
            api = Progeta(http)
            try:
                api.require_login()
                result = work(api)
            except AuthError as exc:
                if attempt == 1 and exc.reason == "sessionExpired" and auth.can_renew(self.env):
                    info("session expired: renewing it with the saved browser profile...")
                    auth.refresh(self.store, self.env, http.base_url)
                    continue
                raise
            self._remember(http)
            return result
        raise AuthError("Could not renew the session")  # pragma: no cover

    def _remember(self, http: Http) -> None:
        session = self.store.load()
        if session is None or http.cookie is None:
            return
        if http.cookie != session.cookie or http.rotated:
            session.cookie = http.cookie
        from progeta_cli.session import now_iso

        session.last_ok = now_iso()
        self.store.save(session)

    # ------------------------------------------------------------------ writes

    def guard_write(
        self, *, action: str, request: dict[str, Any], yes: bool, dry_run: bool, summary: str
    ) -> bool:
        """Apply read-only mode, ``--dry-run`` and confirmation. True means: go ahead."""
        self.policy.require_writable(action)
        if dry_run:
            self.printer.item({"dryRun": True, "action": action, "request": request})
            return False
        confirm(summary, yes=yes, action=action)
        return True


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stderr.isatty()


def confirm(summary: str, *, yes: bool, action: str) -> None:
    if yes:
        return
    if _interactive():
        click.echo(summary, err=True)
        if not click.confirm("Send it to Progeta?", default=False, err=True):
            raise ConfirmationRequired("Cancelled by user", reason="cancelled")
        return
    raise ConfirmationRequired(
        f"{action} needs confirmation",
        hint="Review the action (use --dry-run to preview it), then re-run with --yes.",
        details={"action": action},
    )


__all__ = ["AppContext", "ProgetaError", "confirm", "rome_now"]
