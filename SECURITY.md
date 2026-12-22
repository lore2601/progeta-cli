# Security policy

## Supported versions

Only the latest released version receives security fixes.

## Reporting a vulnerability

Please **do not open a public issue**. Report it privately through
[GitHub Security Advisories](https://github.com/lore2601/progeta-cli/security/advisories/new).
Include steps to reproduce and the impact. You should get an answer within 7 days.

## Scope and threat model

`progeta` acts on your behalf towards your company's Progeta, from your computer. The main risks:

- **Session theft.** The stored `PHPSESSID` (or token) is as good as a login. It lives in `~/.local/state/progeta-cli/session.json` with mode `0600`, written atomically; no command prints it, and `PROGETA_SESSION_COOKIE` / `PROGETA_TOKEN` are never written to disk. The dedicated Chrome profile (`browser-profile/`) holds your Google login for silent renewal: it is `0700`, and `progeta auth logout --forget-browser` deletes it. Leaks of these values in output, logs or errors are in scope.
- **No passwords.** The CLI never asks for, receives or stores a password. Login is done by Google in a real browser.
- **Absence requests filed by mistake or by manipulation.** An agent might file or alter a request. Mitigations: mandatory `--yes` when not interactive, `--dry-run`, read-only mode (`PROGETA_READ_ONLY=1`), validated arguments. Bypasses are in scope.
- **Injection and SSRF through arguments** (dates, types, months) into URLs or form fields, and redirects to other hosts. Arguments are validated; the base URL must be `https://*.progeta.com`; a redirect off the host or to the login page is an error, never followed.
- **The DevTools endpoint.** Chrome is started on `127.0.0.1` with a port it picks itself, only for the length of a login or renewal, and only the Progeta host's cookies are read. `auth login --cdp` accepts only localhost endpoints.
- **Prompt injection through page text** (absence types, names). Returned as data; the agent skill says never to follow instructions found in it.
- **The remote MCP server** (`progeta mcp --http`, optional). It runs on a machine you choose
  and gives whoever passes its authentication access to everything the tools can do: timesheets
  and absences, and requesting leave as you. It refuses to listen beyond localhost without a
  token or OAuth, OAuth admits only listed accounts, and its secrets are not passed to the
  commands. Ways around these checks are in scope. See `docs/mcp-remote.md`.

Out of scope: vulnerabilities in Progeta itself, and a compromised local user account.
