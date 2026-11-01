# Contributing

Thanks for helping improve `progeta`!

## Development setup

```bash
git clone git@github.com:lore2601/progeta-cli.git
cd progeta-cli
uv sync
uv run progeta --help
uv run pre-commit install   # optional
```

## Checks (same as CI)

```bash
uv run ruff format src tests
uv run ruff check src tests
uv run mypy
uv run pytest --cov
```

Unit tests never touch the real Progeta: HTTP is mocked with [`responses`](https://github.com/getsentry/responses), and the browser test only talks to a local fake server (it is skipped when Chrome is missing).

## Design guidelines

- **stdout is data only.** Diagnostics go to stderr. Every failure raises a `ProgetaError` subclass with a documented exit code.
- **Your own account, politely.** All requests go through `Http`: honest User-Agent, timeouts, same-host check. No password handling, no bypass of the Google login.
- **Anything that changes data goes through `AppContext.guard_write`.**
- **Validate every argument** with `progeta_cli.validation` before it reaches a URL or a form; agents generate arguments.
- **Parsers fail loudly** with `reason="unexpectedResponse"`.
- **Synthetic fixtures only.** Do not commit real timesheets, names, cookies or tokens.
- Update `README.md`, `docs/`, `skills/progeta/SKILL.md` and `CHANGELOG.md` (Unreleased) for user-facing changes.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `ci:`, `refactor:`, `test:`, `deps:`).

## Releasing (maintainers)

1. Update `__version__` in `src/progeta_cli/__init__.py`, the versions in `.claude-plugin/*.json`, and move the `Unreleased` notes in `CHANGELOG.md` under the new version.
2. Commit, then tag and push: `git tag v0.1.0 && git push origin v0.1.0`.
3. The **Release** workflow tests, builds, attests and creates the GitHub release. PyPI publishing is off until you configure a trusted publisher and set the repository variable `PYPI_PUBLISH=true`.
