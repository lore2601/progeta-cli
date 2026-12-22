# progeta: timesheet, ferie and permessi from the command line

[![CI](https://github.com/lore2601/progeta-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/lore2601/progeta-cli/actions/workflows/ci.yml)
[![CodeQL](https://github.com/lore2601/progeta-cli/actions/workflows/codeql.yml/badge.svg)](https://github.com/lore2601/progeta-cli/actions/workflows/codeql.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

`progeta` is a command-line interface for **Progeta** (the Sinapto-based web app many Italian companies use for timesheets, vacation and leave, e.g. `https://yourcompany.progeta.com`). It is meant for **AI agents** (Claude Code, Gemini CLI, Codex, scripts) and for people who want to know *how many hours am I missing this month?* or *how much vacation do I have left?* without opening the site.

It does what you can already do in your browser, with your own account: it reads your timesheet, computes what is missing, shows your vacation and leave balances and your absence requests, and can file a request (with `--dry-run` and confirmation). It **logs in and keeps the session alive** for you.

> **Not tested yet: `absences request`.** Everything that *reads* has been run against a real Progeta, but the command that *files* a vacation or leave request has never been submitted for real (only previewed with `--dry-run`, which does not send anything). Its form fields were read from the page, so it may be rejected, may need adjustments for your company, and the answer is not parsed. Use `--dry-run` first, then check `progeta absences list --pending` in the web app, and expect to fix things. Reports are welcome.

> **Unofficial.** Not affiliated with or endorsed by Progeta/Sinapto. It scrapes pages and calls endpoints that the web app itself uses, which can change without notice: see [docs/status.md](docs/status.md) for what has been verified against the real site and what has not.

```console
$ progeta timesheet month
from             2026-10-01
to               2026-10-31
workedHours      165.0
absenceHours     8.0
totalHours       173.0
workingDays      22
expectedHours    176.0
balanceHours     -3.0
missingHours     3.0
calendar         progeta
portletHours     4.5

$ progeta timesheet missing
DATE        WEEKDAY  HOURS  MISSING
2026-10-13  Tue      4.0    4.0
2026-10-16  Fri      7.5    0.5
missingHours: 3.0  balanceHours: -3.0  calendar: progeta

$ progeta absences balance
vacationHours   52.5
leaveHours      120.25
objectiveHours  40.0

$ progeta absences list
TYPE      FROM        FROM H  TO          TO H   STATUS     APPROVED BY
FERIE     24/12/2026  09:00   24/12/2026  18:00  Approvata  Anna Bianchi
PERMESSO  08/01/2027  14:00   08/01/2027  18:00  In attesa

$ progeta absences request ferie --from 2026-12-24 --dry-run     # preview, sends nothing
```

(Sample output from synthetic data.)

## Features

- **Hours.** Monthly total against `working days x 8`, net balance and the days that are short (`timesheet month|missing|days|entries`). The working-day calendar comes from Progeta itself, so public holidays are right.
- **Vacation and leave.** Remaining ferie, permessi and objective hours; your requests and their status (`absences balance|list`).
- **Colleagues.** `absences team -u rossi --from today --to 2026-12-31` shows who is off and when, from the company holiday plan (the same grid you see in the site): planned vs. waiting for approval, merged into periods, half days included. `--on DATE` answers "who is out on that day?".
- **Requests (untested).** `absences request ferie --from ... --to ...` with preview, confirmation and read-only mode. **Never submitted for real: see the notice above.** Absence types and their ids are read from your own Progeta, nothing is hard-coded.
- **Login that lasts.** Progeta signs the browser in with Google (SAML), which a CLI cannot do alone. The simple way out is Progeta's own **personal access token** (`/user/user-tokens`): `wl-paste | progeta auth login --token` and you are done, no Google and no Chrome, until the token expires. As a fallback, `progeta auth login --browser` signs in through a dedicated Chrome profile, `auth refresh` tries to renew it headlessly, `auth keepalive` pings Progeta and `auth service` prints a systemd unit. Details: [docs/auth.md](docs/auth.md).
- **Agent-friendly:** JSON when piped, `--fields`, stable exit codes, JSON errors with hints, `progeta schema`, a ready-made [agent skill](skills/progeta/SKILL.md) and a Claude Code plugin.

## Install

Requires Python 3.11+. Dependencies: `click` and `requests`. Chrome/Chromium is needed only for the `--browser` fallback.

```bash
pipx install git+https://github.com/lore2601/progeta-cli    # or: uv tool install git+https://github.com/lore2601/progeta-cli
# in Progeta: Profile > Access Tokens > create a token (long expiry), copy it, then:
wl-paste | progeta auth login --token                        # or xclip -o -selection clipboard / pbpaste
progeta doctor                                               # checks login and every page the CLI reads
```

Tell it your company once: `export PROGETA_URL=https://yourcompany.progeta.com` (or `url = "..."` in `progeta config init`'s file). Only `*.progeta.com` is accepted.

## Commands

| Command | What it does |
|---|---|
| `progeta auth login` | `--token` (recommended), `--browser`, `--cdp URL`, `--cookie` |
| `progeta auth status` / `whoami` | Is the session alive, how it was made, can it renew itself |
| `progeta auth refresh` | Renew the session headlessly with the saved Chrome profile |
| `progeta auth keepalive` | Ping every N seconds; renew when it expires (`--once` for cron) |
| `progeta auth service` | Print/write a systemd user unit for `keepalive` |
| `progeta auth logout` | Delete the stored session (`--forget-browser` removes the Google profile too) |
| `progeta timesheet month [-m YYYY-MM]` | Worked, absent, expected, balance, missing |
| `progeta timesheet missing` | Days short of hours, up to today |
| `progeta timesheet days / entries` | Hours per day / every registered entry |
| `progeta absences balance / list / types` | Ferie, permessi, objective; requests; your company's absence types |
| `progeta absences team [-u NAME] [--on D]` | Colleagues' absences from the company plan |
| `progeta absences request TYPE --from D [--to D]` | File an absence request (**untested**) |
| `progeta mcp [--read-only]` | Run as an [MCP server](docs/mcp.md) |
| `progeta config show / init`, `doctor`, `schema` | Setup, health check, machine-readable command list |

Global options go **before** the command: `-f json|ndjson|table`, `--fields a,b`, `--raw`, `--debug`.

## Safety

- Reading is the default. The only command that changes anything is `absences request` (**untested**), and it needs `--yes` (or an interactive "yes"), honours `--dry-run` and `PROGETA_READ_ONLY=1`.
- **No password is ever asked for or stored.** The login is Google's, in a real browser. What is stored is the Progeta session cookie, in a `0600` file; `auth status` never prints it.
- Only `https://*.progeta.com` is contacted (also across redirects). A redirect to the login page is reported as `sessionExpired`, never followed.
- Read [SECURITY.md](SECURITY.md) for the threat model.

## For AI agents

See [docs/agents.md](docs/agents.md) and the skill in [skills/progeta/SKILL.md](skills/progeta/SKILL.md). Install it as a Claude Code plugin from this repository (`.claude-plugin/`).

## MCP server

The same commands are available as an [MCP](https://modelcontextprotocol.io/) server, for Claude Code, Claude Desktop, OpenAI Codex, Google Antigravity, Gemini CLI, Cursor and other clients:

```bash
pipx install --force "progeta-cli[mcp] @ git+https://github.com/lore2601/progeta-cli"
claude mcp add --scope user progeta -- progeta mcp      # Claude Code
codex mcp add progeta -- progeta mcp                    # OpenAI Codex
```

Writing tools keep the same policy and need `yes=true`; `progeta mcp --read-only` leaves them out. **[docs/mcp.md](docs/mcp.md)** has the setup for every client, the list of tools and how it works.

To use it from claude.ai, ChatGPT or another computer, `progeta mcp --http` runs on a server, with authentication. It never uses credentials stored there: each person sends their own token. See **[docs/mcp-remote.md](docs/mcp-remote.md)**.

## License

Apache-2.0. Contributions welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
