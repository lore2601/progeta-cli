"""``progeta auth``: log in, keep the session alive, renew it, log out."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import click

from progeta_cli import auth, browser, validation
from progeta_cli.commands._common import pass_app
from progeta_cli.context import AppContext
from progeta_cli.errors import ValidationError
from progeta_cli.output import info


@click.group("auth")
def group() -> None:
    """Sign in to Progeta, keep the session alive and renew it."""


def _secret(prompt: str, from_stdin: bool, env_value: str | None) -> str:
    if env_value:
        return env_value
    if from_stdin or not sys.stdin.isatty():
        text = sys.stdin.readline().strip()
        if not text:
            raise ValidationError("Nothing received on stdin")
        return text
    return str(click.prompt(prompt, hide_input=True, err=True)).strip()


@group.command("login")
@click.option(
    "--browser",
    "use_browser",
    is_flag=True,
    help="Open a dedicated Chrome, sign in with Google once; enables silent renewal (best).",
)
@click.option(
    "--cdp",
    metavar="URL",
    default=None,
    help="Read the session of a Chrome you started with --remote-debugging-port "
    "(e.g. http://127.0.0.1:9222).",
)
@click.option("--cookie", is_flag=True, help="Paste the PHPSESSID cookie (hidden prompt or stdin).")
@click.option(
    "--token",
    is_flag=True,
    help="Use a personal access token from the Access Tokens page (recommended).",
)
@click.option(
    "--token-header",
    type=click.Choice(["x-api-key", "bearer"]),
    default="x-api-key",
    show_default=True,
    help="How the token is sent (Progeta accepts x-api-key).",
)
@click.option(
    "--timeout",
    type=click.IntRange(10, 1800),
    default=300,
    show_default=True,
    help="Seconds to wait for the interactive login.",
)
@pass_app
def login(
    app: AppContext,
    use_browser: bool,
    cdp: str | None,
    cookie: bool,
    token: bool,
    token_header: str,
    timeout: int,
) -> None:
    """Sign in. Progeta uses Google SAML, so a browser (or its cookie) is needed.

    \b
    Recommended:  create a token at <your Progeta>/user/user-tokens, copy it, then
                  wl-paste | progeta auth login --token      (or xclip/pbpaste)
    It needs no Google login and no browser. Alternative: `--browser` (a dedicated Chrome
    profile; renewal depends on Google keeping that profile signed in).
    Passwords are never asked for or stored; secrets are kept in a 0600 file.
    """
    chosen = [bool(use_browser), bool(cdp), cookie, token]
    if sum(chosen) != 1:
        raise ValidationError(
            "Choose exactly one of --browser, --cdp, --cookie, --token",
            hint="Most people want `--token` (see `progeta auth login --help`).",
        )
    base_url = app.config.base_url
    if use_browser:
        info("Opening Chrome: sign in to Progeta with Google, then wait...")
        result = auth.login_browser(
            app.store, app.env, base_url, headless=False, timeout=timeout, log=info
        )
    elif cdp:
        values = browser.cookies_for(cdp, base_url)
        live = [v for v in values if auth.check_cookie(base_url, v)]
        if not live:
            raise ValidationError(
                "That Chrome has no logged-in Progeta session",
                hint=f"Open {base_url} in it and sign in first.",
            )
        result = auth.login_cookie(app.store, base_url, live[0], "cookie")
    elif cookie:
        value = _secret("PHPSESSID cookie value", False, app.env.get("PROGETA_SESSION_COOKIE"))
        result = auth.login_cookie(app.store, base_url, validation.cookie_value(value), "cookie")
    else:
        value = _secret("Access token", False, app.env.get("PROGETA_TOKEN"))
        result = auth.login_token(app.store, base_url, validation.token_value(value), token_header)
    result["canRenewHeadless"] = auth.can_renew(app.env)
    app.printer.item(result)


@group.command("status")
@click.option("--offline", is_flag=True, help="Do not call Progeta, only read the stored login.")
@pass_app
def status(app: AppContext, offline: bool) -> None:
    """Whether you are logged in, how, and whether the session can renew itself."""
    app.printer.item(auth.status(app.store, app.env, online=not offline))


@group.command("refresh")
@click.option("--timeout", type=click.IntRange(10, 600), default=60, show_default=True)
@pass_app
def refresh(app: AppContext, timeout: int) -> None:
    """Renew the session headlessly with the saved browser profile (no interaction)."""
    app.printer.item(
        auth.refresh(app.store, app.env, app.config.base_url, timeout=timeout, log=info)
    )


@group.command("keepalive")
@click.option(
    "--interval",
    type=click.IntRange(30, 86400),
    default=None,
    help="Seconds between pings (default: session.keepalive_interval, 600).",
)
@click.option("--once", is_flag=True, help="Ping once and exit (exit 2 if the session is dead).")
@click.option(
    "--no-renew", is_flag=True, help="Do not try to renew an expired session with the browser."
)
@pass_app
def keepalive(app: AppContext, interval: int | None, once: bool, no_renew: bool) -> None:
    """Ping Progeta periodically so the session stays alive; renew it when it expires.

    Prints one JSON line per ping. Run it in a terminal multiplexer, or as a service
    (see `progeta auth service`).
    """
    code = auth.keepalive(
        app.store,
        app.env,
        interval=interval or app.config.keepalive_interval,
        once=once,
        auto_refresh=not no_renew,
        emit=lambda entry: click.echo(json.dumps(entry, ensure_ascii=False)),
    )
    if code:
        raise click.exceptions.Exit(code)


@group.command("service")
@click.option("--interval", type=click.IntRange(30, 86400), default=600, show_default=True)
@click.option("--write", is_flag=True, help="Write the unit to ~/.config/systemd/user.")
@pass_app
def service(app: AppContext, interval: int, write: bool) -> None:
    """Print (or write) a systemd user unit that runs `auth keepalive` in the background."""
    exe = shutil.which("progeta") or f"{sys.executable} -m progeta_cli"
    unit, enable = auth.systemd_unit(exe, interval)
    result = {"unit": unit, "enable": enable}
    if write:
        target = Path.home() / ".config/systemd/user/progeta-keepalive.service"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(unit, encoding="utf-8")
        result["written"] = str(target)
    app.printer.item(result)


@group.command("logout")
@click.option(
    "--forget-browser",
    is_flag=True,
    help="Also delete the dedicated Chrome profile (Google login).",
)
@pass_app
def logout(app: AppContext, forget_browser: bool) -> None:
    """Delete the stored session (and optionally the browser profile)."""
    from progeta_cli import config as cfg

    removed = app.store.delete()
    profile = cfg.browser_profile_dir(app.env)
    forgot = False
    if forget_browser and profile.is_dir():
        shutil.rmtree(profile)
        forgot = True
    app.printer.item({"loggedOut": True, "removed": removed, "browserProfileRemoved": forgot})


@group.command("whoami")
@pass_app
def whoami(app: AppContext) -> None:
    """The Progeta user of the current session."""
    user = app.with_session(lambda api: api.logged_user())
    app.printer.item({"status": user.get("status"), "user": auth._user_summary(user)})
