# progeta: timesheet, ferie and permessi from the command line

[![CI](https://github.com/rolench/progeta-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/rolench/progeta-cli/actions/workflows/ci.yml)
[![CodeQL](https://github.com/rolench/progeta-cli/actions/workflows/codeql.yml/badge.svg)](https://github.com/rolench/progeta-cli/actions/workflows/codeql.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

`progeta` is a command-line interface for **Progeta** (the Sinapto-based web app many Italian companies use for timesheets, vacation and leave, e.g. `https://yourcompany.progeta.com`). It is meant for **AI agents** (Claude Code, Gemini CLI, Codex, scripts) and for people who want to know *how many hours am I missing this month?* or *how much vacation do I have left?* without opening the site.

It does what you can already do in your browser, with your own account: it reads your timesheet, computes what is missing, shows your vacation and leave balances and your absence requests, and can file a request (with `--dry-run` and confirmation). It **logs in and keeps the session alive** for you.

> **Not tested yet: `absences request`.** Everything that *reads* has been run against a real Progeta, but the command that *files* a vacation or leave request has never been submitted for real (only previewed with `--dry-run`, which does not send anything). Its form fields were read from the page, so it may be rejected, may need adjustments for your company, and the answer is not parsed. Use `--dry-run` first, then check `progeta absences list --pending` in the web app, and expect to fix things. Reports are welcome.

> **Unofficial.** Not affiliated with or endorsed by Progeta/Sinapto. It scrapes pages and calls endpoints that the web app itself uses, which can change without notice. Login with a token, `timesheet` and `absences balance|list|team` were run against the real site; whether `keepalive` extends a session is not known.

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
- **Login that lasts.** Progeta signs the browser in with Google (SAML), which a CLI cannot do alone. The simple way out is Progeta's own **personal access token** (`/user/user-tokens`): `wl-paste | progeta auth login --token` and you are done, no Google and no Chrome, until the token expires. As a fallback, `progeta auth login --browser` signs in through a dedicated Chrome profile, `auth refresh` tries to renew it headlessly, `auth keepalive` pings Progeta and `auth service` prints a systemd unit. Prefer the token: in our test on a real Workspace account the headless renewal did not work, because Google asked to sign in again. For CI, `PROGETA_TOKEN` avoids writing anything to disk.
- **Agent-friendly:** JSON when piped, `--fields`, stable exit codes, JSON errors with hints, `progeta schema`, a ready-made [agent skill](skills/progeta/SKILL.md) and a Claude Code plugin.

## Install

Requires Python 3.11+. Dependencies: `click` and `requests`. Chrome/Chromium is needed only for the `--browser` fallback.

```bash
pipx install git+https://github.com/rolench/progeta-cli    # or: uv tool install git+https://github.com/rolench/progeta-cli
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
| `progeta mcp [--read-only]` | Run as an [MCP server](#mcp-server) |
| `progeta config show / init`, `doctor`, `schema` | Setup, health check, machine-readable command list |

Global options go **before** the command: `-f json|ndjson|table`, `--fields a,b`, `--raw`, `--debug`.

## Safety

- Reading is the default. The only command that changes anything is `absences request` (**untested**), and it needs `--yes` (or an interactive "yes"), honours `--dry-run` and `PROGETA_READ_ONLY=1`.
- **No password is ever asked for or stored.** The login is Google's, in a real browser. What is stored is the Progeta session cookie, in a `0600` file; `auth status` never prints it.
- Only `https://*.progeta.com` is contacted (also across redirects). A redirect to the login page is reported as `sessionExpired`, never followed.
- Read [SECURITY.md](SECURITY.md) for the threat model.

## For AI agents

See the skill in [skills/progeta/SKILL.md](skills/progeta/SKILL.md). Install it as a Claude Code plugin from this repository (`.claude-plugin/`).

## MCP server

> **Experimental, on the `mcp` branch only.** It is not in the released package, and it has only been checked with automated tests: nobody has used it with a real client or a real account yet. Please [report](https://github.com/rolench/progeta-cli/issues) what does not work.

The same commands are available as a local [MCP](https://modelcontextprotocol.io/) server, for clients that do not run shell commands:

```bash
pipx install --force "progeta-cli[mcp] @ git+https://github.com/rolench/progeta-cli@mcp"
claude mcp add --scope user progeta -- progeta mcp      # Claude Code
```

For Claude Desktop and others, add a stdio server with command `progeta` (its full path) and argument `mcp`. Writing tools keep the same policy and need `yes=true`; `progeta mcp --read-only` leaves them out. `progeta mcp --list-tools` prints the tools. If an agent can run shell commands, the skill is enough.

### Remote server

`progeta mcp --http` (extra `remote`, or the [`Dockerfile`](Dockerfile)) serves the tools over HTTP. It does not listen beyond localhost without authentication. Each caller sends their own credentials in the headers `X-Progeta-Token`, and sees only what those allow. Credentials stored on the server are never used. Who may call it at all is a separate choice:

| Variable | Value |
|---|---|
| `PROGETA_MCP_TOKEN` | A shared secret of at least 32 characters (`openssl rand -hex 32`), sent as `Authorization: Bearer` |
| `PROGETA_MCP_OAUTH`, `PROGETA_MCP_OAUTH_CLIENT_ID`, `PROGETA_MCP_OAUTH_CLIENT_SECRET` | Instead of the token, or with it: `google` or `github`, and the OAuth app you create, with callback `https://YOUR-HOST/auth/callback` |
| `PROGETA_MCP_ALLOWED_USERS` | Who may log in: Google e-mail addresses, or GitHub user names or numeric ids (safer; a name made only of digits is not accepted) |
| `PROGETA_MCP_PUBLIC_URL` | `https://YOUR-HOST` |
| `PROGETA_URL` | The address of your Progeta |

With the variables in `mcp.env` (`chmod 600`):

```bash
docker build -t progeta-mcp "https://github.com/rolench/progeta-cli.git#mcp"
docker run -d --name progeta-mcp --restart unless-stopped --env-file mcp.env \
  -p 127.0.0.1:8000:8000 -v progeta-data:/data progeta-mcp --read-only
caddy reverse-proxy --from YOUR-HOST --to 127.0.0.1:8000     # HTTPS
```

```bash
claude mcp add --scope user --transport http progeta https://YOUR-HOST/mcp \
  --header "Authorization: Bearer $PROGETA_MCP_TOKEN" \
  --header "X-Progeta-Token: $PROGETA_TOKEN"
```

claude.ai works only if its connector form lets you add those headers. ChatGPT cannot send them.

## License

Apache-2.0. Contributions welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
