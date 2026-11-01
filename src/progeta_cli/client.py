"""Progeta endpoints used by the CLI (all with the session of :class:`~progeta_cli.http.Http`)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import requests

from progeta_cli.errors import AuthError, UpstreamError
from progeta_cli.http import Http, expired

PERIOD = "/project/ws/timesheet/perioddata"
DAYS = "/core/ws/time/get-days-by-month-range"
INCOMPLETE = "/project/ws/v2/timesheet/incomplete-timesheet"
LOGGED_USER = "/user/ws/auth/loggeduser"
HOLIDAYS_PAGE = "/project/holidays_user"
TEAM_PAGE = "/project/holidays"
ABSENCE_FORM = "/project/extras/richiesta_ferie/new"
ABSENCE_INSERT = "/project/extras/richiesta_ferie/insert/"


def _unexpected(what: str, response: requests.Response) -> UpstreamError:
    return UpstreamError(
        f"Unexpected answer from Progeta for {what}",
        hint="The site may have changed: run `progeta doctor` and report it if it persists.",
        reason="unexpectedResponse",
        http_status=response.status_code,
    )


def _json(response: requests.Response, what: str) -> Any:
    try:
        return json.loads(response.text)
    except ValueError as exc:
        if expired(response.url) or "saml" in response.text[:2000].lower():
            raise AuthError(
                "The Progeta session is no longer valid",
                hint="Run `progeta auth refresh` or `progeta auth login`.",
                reason="sessionExpired",
            ) from exc
        raise _unexpected(what, response) from exc


def _data(payload: Any, what: str, response: requests.Response) -> Any:
    if not isinstance(payload, dict) or "data" not in payload:
        raise _unexpected(what, response)
    errors = payload.get("errors")
    if errors:
        raise UpstreamError(
            f"Progeta reported an error for {what}: {errors}", reason="upstreamRejected"
        )
    return payload["data"]


class Progeta:
    def __init__(self, http: Http) -> None:
        self.http = http

    # ------------------------------------------------------------------ identity

    def logged_user(self) -> dict[str, Any]:
        """``{"status": "loggedin"|"loggedout", "userdata": {...}}`` (the health check)."""
        response = self.http.get(LOGGED_USER, check_login=False)
        payload = _json(response, "the login status")
        data = payload.get("data", payload) if isinstance(payload, dict) else None
        if not isinstance(data, dict) or "status" not in data:
            raise _unexpected("the login status", response)
        return data

    def is_logged_in(self) -> bool:
        return self.logged_user().get("status") == "loggedin"

    def require_login(self) -> dict[str, Any]:
        user = self.logged_user()
        if user.get("status") != "loggedin":
            raise AuthError(
                "Progeta says you are logged out",
                hint="Run `progeta auth refresh` or `progeta auth login`.",
                reason="sessionExpired",
            )
        return user

    # ------------------------------------------------------------------ timesheet

    def hours(self, start: date, end: date) -> list[dict[str, Any]]:
        """One row per registered cost (``data.hours`` of ``perioddata``)."""
        response = self.http.get(
            PERIOD, params={"date_from": start.isoformat(), "date_to": end.isoformat()}
        )
        data = _data(_json(response, "the timesheet"), "the timesheet", response)
        rows = data.get("hours") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise _unexpected("the timesheet", response)
        return [r for r in rows if isinstance(r, dict)]

    def working_days(self, start: date, end: date) -> dict[str, Any]:
        """``{"2026-10": {"working_days_count": 22, ...}}``."""
        response = self.http.get(DAYS, params={"from": start.isoformat(), "to": end.isoformat()})
        payload = _json(response, "the working days")
        data = payload.get("data", payload) if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise _unexpected("the working days", response)
        return data

    def hours_to_report(self) -> float | None:
        """The homepage portlet "Ore ancora da consuntivare" (only days short of hours)."""
        response = self.http.get(INCOMPLETE, params={"accept": "portlet"})
        data = _data(_json(response, "the portlet"), "the portlet", response)
        try:
            return float(data["values"][0]["value"])
        except (KeyError, IndexError, TypeError, ValueError):
            return None

    # ------------------------------------------------------------------ absences

    def holidays_html(self, *, show_approved: bool = True) -> str:
        params = {"visualizza_anche_approvate": "1"} if show_approved else None
        response = self.http.get(HOLIDAYS_PAGE, params=params)
        if "Ferie residue" not in response.text and "Tipo assenza" not in response.text:
            if "saml" in response.text[:3000].lower():
                raise AuthError(
                    "The Progeta session is no longer valid",
                    hint="Run `progeta auth refresh` or `progeta auth login`.",
                    reason="sessionExpired",
                )
            raise _unexpected("the absences page", response)
        return response.text

    def team_html(self, start: date, end: date) -> str:
        """The company holiday plan grid ("Piano ferie aziendale") for a date range."""
        response = self.http.get(
            TEAM_PAGE,
            params={
                "filter[date_from_ita]": start.strftime("%d/%m/%Y"),
                "filter[date_to_ita]": end.strftime("%d/%m/%Y"),
            },
        )
        if "id_form_project_report_holidays" not in response.text:
            if "saml" in response.text[:3000].lower():
                raise AuthError(
                    "The Progeta session is no longer valid",
                    hint="Run `progeta auth login --token`.",
                    reason="sessionExpired",
                )
            raise _unexpected("the holiday plan", response)
        return response.text

    def absence_form_html(self) -> str:
        return self.http.get(ABSENCE_FORM).text

    def submit_absence(self, fields: dict[str, str]) -> requests.Response:
        return self.http.post(ABSENCE_INSERT, data=fields)
