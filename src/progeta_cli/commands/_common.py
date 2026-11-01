"""Shared decorators for command modules."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

import click

from progeta_cli.context import AppContext

F = TypeVar("F", bound=Callable[..., Any])

pass_app = click.make_pass_decorator(AppContext)


def write_options(fn: F) -> F:
    fn = click.option("--dry-run", is_flag=True, help="Print what would be sent and exit.")(fn)
    fn = click.option(
        "-y",
        "--yes",
        is_flag=True,
        help="Do not ask for confirmation (required when not on a TTY).",
    )(fn)
    return fn
