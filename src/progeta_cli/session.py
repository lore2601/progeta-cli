"""The stored login: a ``PHPSESSID`` cookie and/or a personal access token, with 0600 perms.

Progeta signs people in through SAML with Google Workspace, which a CLI cannot do on its own.
The CLI therefore keeps what the browser got (the session cookie) and tries hard to keep it
alive and renewable: see :mod:`progeta_cli.auth` and :mod:`progeta_cli.browser`.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from progeta_cli import config as cfg
from progeta_cli.errors import AuthError

TOKEN_HEADERS = ("x-api-key", "bearer")


@dataclass
class Session:
    base_url: str
    method: str = "cookie"  # cookie | browser | token
    cookie: str | None = None
    token: str | None = None
    token_header: str = "x-api-key"  # noqa: S105
    saved_at: str | None = None
    last_ok: str | None = None
    refreshed_at: str | None = None
    user: dict[str, Any] = field(default_factory=dict)

    def public(self) -> dict[str, Any]:
        """Everything except the secrets."""
        data = asdict(self)
        data["hasCookie"] = bool(data.pop("cookie"))
        data["hasToken"] = bool(data.pop("token"))
        return data


class SessionStore:
    """Reads and writes ``session.json``. ``PROGETA_SESSION_COOKIE`` overrides the file."""

    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        self.env = os.environ if env is None else env
        self.path: Path = cfg.session_path(self.env)

    def load(self) -> Session | None:
        if self.env.get("PROGETA_SESSION_COOKIE") or self.env.get("PROGETA_TOKEN"):
            return Session(
                base_url=cfg.load_config(self.env).base_url,
                method="token" if self.env.get("PROGETA_TOKEN") else "cookie",
                cookie=self.env.get("PROGETA_SESSION_COOKIE"),
                token=self.env.get("PROGETA_TOKEN"),
                token_header=self.env.get("PROGETA_TOKEN_HEADER", "x-api-key"),
            )
        if not self.path.is_file():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return Session(**{k: v for k, v in data.items() if k in Session.__dataclass_fields__})
        except (OSError, ValueError, TypeError) as exc:
            raise AuthError(
                f"Stored session at {self.path} is corrupted",
                hint="Run `progeta auth logout` and `progeta auth login` again.",
                reason="sessionCorrupted",
            ) from exc

    def save(self, session: Session) -> None:
        if self.env.get("PROGETA_SESSION_COOKIE") or self.env.get("PROGETA_TOKEN"):
            return  # secrets come from the environment: never write them to disk
        cfg.write_private(self.path, json.dumps(asdict(session), indent=2))

    def delete(self) -> bool:
        if self.path.is_file():
            self.path.unlink()
            return True
        return False


def now_iso(clock: datetime | None = None) -> str:
    return (clock or datetime.now().astimezone()).isoformat(timespec="seconds")
