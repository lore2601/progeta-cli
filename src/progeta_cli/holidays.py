"""Parsers for the server-rendered "Le mie assenze" page (balances and requests)."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any

from progeta_cli.errors import UpstreamError, ValidationError
from progeta_cli.htmlutil import Node, parse_html

BALANCE_KEYS = {
    "ferie residue": "vacation",
    "permessi residui": "leave",
    "obiettivo residuo": "objective",
    "obiettivo": "objective",
}
HOURS_RE = re.compile(r"(-?\d[\d.]*(?:,\d+)?)\s*ore", re.IGNORECASE)
ROW_FIELDS = {
    "tipo assenza": "type",
    "dal": "from",
    "dalle ore": "fromTime",
    "al": "to",
    "fino alle ore": "toTime",
    "stato": "status",
    "approvate": "approvedBy",
    "del": "approvedOn",
}


def to_hours(text: str) -> float | None:
    """``"52,50 Ore"`` -> 52.5 (Italian decimal comma, optional thousands dot)."""
    match = HOURS_RE.search(text)
    if not match:
        return None
    number = match.group(1)
    if "," in number:
        number = number.replace(".", "").replace(",", ".")
    return float(number)


def parse_balances(html: str) -> dict[str, Any]:
    """Remaining vacation, leave and objective hours, projected to 31 December."""
    root = parse_html(html)
    result: dict[str, Any] = {}
    for span in root.find_all("span"):
        label = span.text().rstrip(":").strip().lower()
        key = BALANCE_KEYS.get(label)
        if key is None or key in result or not span.text().endswith(":"):
            continue
        parent = span.parent
        if parent is None:
            continue
        siblings = [c for c in parent.children if c.tag == "span"]
        index = siblings.index(span)
        for nxt in siblings[index + 1 : index + 2]:
            hours = to_hours(nxt.text())
            if hours is not None:
                result[key] = hours
    if not result:
        raise UpstreamError(
            "No balances found in the absences page",
            hint="The page layout may have changed: run `progeta doctor`.",
            reason="unexpectedResponse",
        )
    return result


def _table(root: Node) -> Node | None:
    return root.find("table", where=lambda n: "tipo assenza" in n.text().lower())


def parse_requests(html: str) -> list[dict[str, Any]]:
    """The rows of the absence-request table (empty when there are none)."""
    table = _table(parse_html(html))
    if table is None:
        return []
    header_row = next(
        (tr for tr in table.find_all("tr") if "tipo assenza" in tr.text().lower()), None
    )
    if header_row is None:
        return []
    # Progeta writes the header with <td> (no <th>) and a leading empty column.
    headers = [ROW_FIELDS.get(c.text().strip().lower(), "") for c in _cells(header_row)]
    rows: list[dict[str, Any]] = []
    for tr in table.find_all("tr"):
        if tr is header_row:
            continue
        cells = _cells(tr)
        if len(cells) < len(headers):
            continue
        row = {h: c.text() for h, c in zip(headers, cells, strict=False) if h}
        if row.get("type"):
            rows.append(row)
    return rows


# --------------------------------------------------------------------------- team plan

TOOLTIP_HOURS = re.compile(r"Assenza:\s*(-?\d+(?:[.,]\d+)?)")


def fold(text: str) -> str:
    """Lowercase without accents, for forgiving name matching."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _cells(row: Node) -> list[Node]:
    return [c for c in row.children if c.tag in {"td", "th"}]


def _span(cell: Node) -> int:
    try:
        return max(int(cell.get("colspan", "1") or 1), 1)
    except ValueError:
        return 1


def _cell_hours(cell: Node) -> float:
    match = TOOLTIP_HOURS.search(cell.get("data-bs-title"))
    text = match.group(1) if match else cell.text()
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return 0.0


def parse_team(html: str, start: date) -> list[dict[str, Any]]:
    """Absences of everyone on the company holiday plan, as periods per person.

    The grid has one row per person and two columns per day (morning, afternoon). A cell
    marked ``TeeHolidaysPlanned`` is a planned absence, ``TeeHolidaysRequested`` one still
    waiting for approval. Contiguous cells of the same kind are merged into one period.
    ``start`` is the first day of the grid (the ``--from`` date sent to Progeta).
    """
    root = parse_html(html)
    table = root.find(
        "table", where=lambda n: any("teepee_holiday" in r.get("class") for r in n.find_all("tr"))
    )
    if table is None:
        raise UpstreamError(
            "No holiday grid found", reason="unexpectedResponse", hint="Run `progeta doctor`."
        )
    periods: list[dict[str, Any]] = []
    for row in table.find_all("tr"):
        if "pj-thead" in row.get("class") or "teepee_holiday" in row.get("class"):
            continue
        cells = _cells(row)
        name = cells[0].text() if cells else ""
        if len(cells) < 3 or not name:
            continue
        pos = 0
        current: dict[str, Any] | None = None
        for cell in cells[1:]:
            span, classes = _span(cell), cell.get("class")
            kind = (
                "planned"
                if "TeeHolidaysPlanned" in classes
                else "requested"
                if "TeeHolidaysRequested" in classes
                else None
            )
            if kind and current and current["status"] == kind and current["_end"] == pos:
                current["_end"] = pos + span
                current["hours"] += _cell_hours(cell)
            elif kind:
                current = {
                    "name": name,
                    "status": kind,
                    "_start": pos,
                    "_end": pos + span,
                    "hours": _cell_hours(cell),
                }
                periods.append(current)
            pos += span
    result = []
    for p in periods:
        first = start + timedelta(days=p["_start"] // 2)
        last = start + timedelta(days=(p["_end"] - 1) // 2)
        half = ""
        if p["_start"] == p["_end"] - 1:
            half = "morning" if p["_start"] % 2 == 0 else "afternoon"
        result.append(
            {
                "name": p["name"],
                "status": p["status"],
                "from": first.isoformat(),
                "to": last.isoformat(),
                "hours": round(p["hours"], 2),
                "part": half or None,
            }
        )
    return result


# --------------------------------------------------------------------------- absence types


def parse_absence_types(form_html: str) -> list[dict[str, Any]]:
    """The absence types of *your* company, read from the request form's drop-down.

    The ids (``voceid``) differ from tenant to tenant, so they are never hard-coded.
    """
    root = parse_html(form_html)
    select = root.find("select", where=lambda n: n.get("name") == "form_data[voceid]")
    if select is None:
        raise UpstreamError(
            "No absence types found in the request form",
            hint="The form may have changed: run `progeta doctor`.",
            reason="unexpectedResponse",
        )
    return [
        {"voceid": int(o.get("value")), "label": o.text()}
        for o in select.find_all("option")
        if o.get("value", "").isdigit()
    ]


def match_absence_type(wanted: str, types: list[dict[str, Any]]) -> dict[str, Any]:
    """A type by exact label, by id, or by words that single one out (accent/case-insensitive)."""
    key = fold(wanted).strip()
    if not key:
        raise ValidationError("Empty absence type")
    exact = [t for t in types if fold(t["label"]).strip() == key or str(t["voceid"]) == key]
    if len(exact) == 1:
        return exact[0]
    words = key.replace("-", " ").replace("_", " ").split()
    loose = exact or [t for t in types if all(w in fold(t["label"]) for w in words)]
    if len(loose) == 1:
        return loose[0]
    if not loose:
        raise ValidationError(
            f"Unknown absence type {wanted!r}",
            hint="Run `progeta absences types` for the list of your company's types.",
        )
    raise ValidationError(
        f"{wanted!r} matches several absence types",
        hint="Use the exact label or the voceid: " + "; ".join(t["label"] for t in loose[:6]),
        reason="ambiguous",
    )
