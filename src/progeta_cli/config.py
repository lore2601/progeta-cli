"""Locations of config and state files, the Progeta base URL and the local policy."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from progeta_cli.errors import PolicyError, SetupError, ValidationError

APP_DIR = "progeta-cli"
TRUE = {"1", "true", "yes", "on"}
DEFAULT_DAILY_HOURS = 8.0

CONFIG_TEMPLATE = """\
# progeta-cli configuration. Every key is optional; environment variables override it.

[defaults]
# format = "auto"        # auto (table on a terminal, JSON otherwise) | json | ndjson | table
url = "https://yourcompany.progeta.com"   # required: your company's Progeta
# daily_hours = 8        # expected hours per working day

[policy]
# read_only = false      # true blocks every action that changes data in Progeta

[session]
# keepalive_interval = 600   # seconds between pings of `progeta auth keepalive`
"""


def _env_path(env: Mapping[str, str], var: str, xdg_var: str, fallback: str) -> Path:
    if env.get(var):
        return Path(env[var]).expanduser()
    base = env.get(xdg_var)
    root = Path(base).expanduser() if base else Path.home() / fallback
    return root / APP_DIR


def config_dir(env: Mapping[str, str] | None = None) -> Path:
    return _env_path(env or os.environ, "PROGETA_CONFIG_DIR", "XDG_CONFIG_HOME", ".config")


def state_dir(env: Mapping[str, str] | None = None) -> Path:
    return _env_path(env or os.environ, "PROGETA_STATE_DIR", "XDG_STATE_HOME", ".local/state")


def config_path(env: Mapping[str, str] | None = None) -> Path:
    env = env or os.environ
    if env.get("PROGETA_CONFIG"):
        return Path(env["PROGETA_CONFIG"]).expanduser()
    return config_dir(env) / "config.toml"


def session_path(env: Mapping[str, str] | None = None) -> Path:
    env = env or os.environ
    if env.get("PROGETA_SESSION_FILE"):
        return Path(env["PROGETA_SESSION_FILE"]).expanduser()
    return state_dir(env) / "session.json"


def browser_profile_dir(env: Mapping[str, str] | None = None) -> Path:
    """Dedicated Chrome profile that keeps the Google login between runs."""
    return state_dir(env or os.environ) / "browser-profile"


def validate_base_url(url: str) -> str:
    """Only Progeta hosts over https (plain http only for localhost, used by tests)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    local = host in {"127.0.0.1", "localhost"}
    if not (host.endswith(".progeta.com") or host == "progeta.com" or local):
        raise ValidationError(
            f"Refusing base URL {url!r}", hint="The URL must be a https://*.progeta.com host."
        )
    if parsed.scheme != "https" and not (local and parsed.scheme == "http"):
        raise ValidationError(f"Base URL {url!r} must use https")
    return url.rstrip("/")


@dataclass(frozen=True)
class Policy:
    read_only: bool = False

    def require_writable(self, what: str = "this action") -> None:
        if self.read_only:
            raise PolicyError(
                f"Read-only mode is on: {what} is blocked",
                hint="Unset PROGETA_READ_ONLY or set policy.read_only = false in config.toml.",
                reason="readOnly",
            )


@dataclass
class Config:
    defaults: dict[str, Any] = field(default_factory=dict)
    session: dict[str, Any] = field(default_factory=dict)
    policy: Policy = field(default_factory=Policy)
    path: Path | None = None

    @property
    def base_url(self) -> str:
        url = self.defaults.get("url")
        if not url:
            raise SetupError(
                "Your Progeta address is not set",
                hint="Set PROGETA_URL=https://yourcompany.progeta.com or `url` in "
                "`progeta config init`'s config.toml.",
                reason="urlMissing",
            )
        return validate_base_url(str(url))

    @property
    def daily_hours(self) -> float:
        return float(self.defaults.get("daily_hours", DEFAULT_DAILY_HOURS))

    @property
    def keepalive_interval(self) -> int:
        return int(self.session.get("keepalive_interval", 600))


def _truthy(value: Any) -> bool:
    return str(value).strip().lower() in TRUE


def load_config(env: Mapping[str, str] | None = None) -> Config:
    env = env or os.environ
    path = config_path(env)
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (tomllib.TOMLDecodeError, OSError) as exc:
            raise ValidationError(
                f"Cannot read {path}: {exc}",
                hint="Fix the file or run `progeta config init --force`.",
            ) from exc
    defaults = dict(data.get("defaults") or {})
    for key, var in (("format", "PROGETA_FORMAT"), ("url", "PROGETA_URL")):
        if env.get(var):
            defaults[key] = env[var]
    if env.get("PROGETA_DAILY_HOURS"):
        try:
            defaults["daily_hours"] = float(env["PROGETA_DAILY_HOURS"])
        except ValueError as exc:
            raise ValidationError("PROGETA_DAILY_HOURS must be a number") from exc
    policy_data = data.get("policy") or {}
    read_only = (
        _truthy(env["PROGETA_READ_ONLY"])
        if "PROGETA_READ_ONLY" in env
        else bool(policy_data.get("read_only", False))
    )
    return Config(
        defaults=defaults,
        session=dict(data.get("session") or {}),
        policy=Policy(read_only=read_only),
        path=path,
    )


def write_private(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` atomically, creating parents, with ``0600`` permissions."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.name == APP_DIR:
        path.parent.chmod(0o700)  # `mkdir(parents=True)` ignores the mode for parents
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    tmp.chmod(0o600)
    os.replace(tmp, path)
