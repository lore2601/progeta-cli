# Notes for coding agents working on this repository

- Python 3.11+, package in `src/progeta_cli`, CLI built with `click`, HTTP with `requests`. Runtime dependencies are only `click` and `requests`: do not add heavy ones (no browser-automation library, no HTML parsing library; `htmlutil.py` is enough, and `browser.py` speaks the DevTools protocol over a tiny WebSocket client).
- Layout:
  - `http.py`: the only place that talks to Progeta (honest User-Agent, retries, same-host check, redirects followed by hand so a bounce to the SAML login becomes `sessionExpired`).
  - `client.py`: the endpoints (`perioddata`, working days, portlet, absences page and form). `timesheet.py` and `holidays.py` are pure (arithmetic, HTML parsers).
  - `session.py`: the stored login (`0600`). `auth.py`: login, status, `refresh`, `ping`, `keepalive`. `browser.py`: dedicated Chrome profile + CDP.
  - `context.py`: `AppContext.with_session` (login check, one silent renewal on expiry, saves rotated cookies) and `guard_write`.
  - `commands/*`: one click group or command per module. `cli.py`: root command and error handling.
- Run `uv run ruff format src tests && uv run ruff check src tests && uv run mypy && uv run pytest` before finishing. Coverage must stay at or above 75% (Windows runs skip the fake-Chrome tests).
- Anything that changes data in Progeta must call `app.guard_write(...)`. Validate every argument in `validation.py`, and add tests for rejected input.
- Never add network calls to unit tests: mock Progeta with `responses` (see `tests/conftest.py`). The Chrome test talks only to a local fake server. Real-site checks are `-m live`.
- Fixtures in `tests/fixtures/` are **synthetic** (no real names, hours or tokens). Never commit cookies, tokens, HAR files or real timesheets.
- Parsers fail loudly: raise `UpstreamError(reason="unexpectedResponse")` rather than guess.
- Do not work around access controls, and never ask for or store passwords. The login stays Google's.
- Keep `skills/progeta/SKILL.md`, `README.md` and `docs/` in sync with the command surface, and `docs/status.md` honest about what is verified.
- MCP mode: `mcp_server.py` is the generic bridge (keep it identical, names aside, in the sibling CLIs) and `mcp_tools.py` the list of tools. A new command must be added to `TOOLS` or, with a reason, to `EXCLUDED`: a test fails otherwise. Never expose a parameter that reads or writes local files, and update the tables in `docs/mcp.md`. The `mcp` package stays an optional extra: import it only inside functions of `mcp_server.py`.
- Remote MCP: `mcp_http.py` serves the same tools over HTTP (FastMCP, `remote` extra). Keep it identical, names aside, in the sibling CLIs, and import it only inside `mcp_cmd.py`. It must never use credentials stored on the server: `REMOTE` in `mcp_tools.py` lists what may pass to the commands, and a new command that needs stored data must be in its `local_only`. It must never start without authentication on an address other than localhost, and OAuth must always check the list of allowed accounts. Document changes in `docs/mcp-remote.md`.
