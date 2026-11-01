"""Entry point for ``python -m progeta_cli`` and the ``progeta`` console script."""

from __future__ import annotations

import sys

from progeta_cli.cli import run


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":  # pragma: no cover
    main()
