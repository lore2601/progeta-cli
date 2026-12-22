# MCP mode

`progeta mcp` turns the CLI into a [Model Context Protocol](https://modelcontextprotocol.io/) server, so an AI application can call it as a set of tools, without a shell. It works with Claude Code, Claude Desktop, OpenAI Codex, Google Antigravity, Gemini CLI, Cursor, VS Code and any other client that starts local (stdio) servers.

To reach it from claude.ai, ChatGPT or another computer, run it on a server: see [mcp-remote.md](mcp-remote.md).

- [CLI or MCP?](#cli-or-mcp)
- [Install](#install)
- [Connect a client](#connect-a-client): [Claude Code](#claude-code) · [Claude Desktop](#claude-desktop) · [OpenAI Codex](#openai-codex) · [Google Antigravity](#google-antigravity) · [Gemini CLI](#gemini-cli) · [Cursor, VS Code, others](#cursor-vs-code-and-others)
- [Tools](#tools)
- [How it works](#how-it-works)
- [Safety](#safety)
- [Troubleshooting](#troubleshooting)

## CLI or MCP?

Both run the same code with the same rules. Pick one per agent: with both, the model sees the same thing twice.

| | CLI + [skill](../skills/progeta/SKILL.md) | MCP |
|---|---|---|
| Needs | an agent that can run shell commands | an MCP client; no shell |
| Good for | coding agents, scripts, pipes, files | desktop apps, agents without a shell, per-tool approval |
| Context cost | none until used | the tool list (about 2,100 tokens), unless the client loads tools on demand |
| Coverage | every command | the commands [listed below](#tools) |

## Install

MCP mode needs Python 3.11+ and the `mcp` extra.

```bash
pipx install --force "progeta-cli[mcp] @ git+https://github.com/lore2601/progeta-cli"
# or: uv tool install --force "progeta-cli[mcp] @ git+https://github.com/lore2601/progeta-cli"
```

Then set your company's address in the config file (`progeta config init`, then `url = "https://yourcompany.progeta.com"`) and sign in once in a terminal: `progeta auth login --token` (see [auth.md](auth.md)).

Check that it works:

```bash
progeta mcp --list-tools      # prints the tools as JSON and exits
```

There is nothing to keep running: the client starts `progeta mcp` when it needs it and stops it afterwards.

**Use the full path if the client does not find the command.** Desktop applications often do not see the `PATH` of your terminal. Run `which progeta` (Windows: `where progeta`) and use the result, for example `/home/you/.local/bin/progeta`, wherever the examples below say `progeta`.

## Connect a client

### Claude Code

```bash
claude mcp add --scope user progeta -- progeta mcp
claude mcp list             # should say: Connected
```

`--scope user` makes it available in all your projects; leave it out for the current project only. To share it with a team, use `--scope project`, which writes `.mcp.json` in the repository:

```json
{
  "mcpServers": {
    "progeta": { "command": "progeta", "args": ["mcp"] }
  }
}
```

To set the address of your company, pass environment variables (`-e` before `--`):

```bash
claude mcp add progeta --scope user -e PROGETA_URL=https://yourcompany.progeta.com -- progeta mcp
```

In a session, `/mcp` shows the server and its tools. Permission rules use the name `mcp__progeta__<tool>`. In `.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "mcp__progeta__progeta_timesheet_month",
      "mcp__progeta__progeta_timesheet_missing",
      "mcp__progeta__progeta_absences_balance",
      "mcp__progeta__progeta_absences_list"
    ],
    "ask": [
      "mcp__progeta__progeta_absences_request"
    ]
  }
}
```

### Claude Desktop

Open *Settings → Developer → Edit Config*, which opens `claude_desktop_config.json`, and add:

```json
{
  "mcpServers": {
    "progeta": { "command": "/full/path/to/progeta", "args": ["mcp"] }
  }
}
```

Then quit and reopen the application.

### OpenAI Codex

```bash
codex mcp add progeta -- progeta mcp
codex mcp list
```

This writes `~/.codex/config.toml`, which the Codex CLI, its IDE extension and the ChatGPT desktop app share. Edit that file for more control:

```toml
[mcp_servers.progeta]
command = "progeta"
args = ["mcp"]
tool_timeout_sec = 150        # Codex gives up after 60 seconds by default
env = { PROGETA_URL = "https://yourcompany.progeta.com" }

[mcp_servers.progeta.tools.progeta_absences_request]
approval_mode = "prompt"      # always ask before this one
```

`enabled_tools` and `disabled_tools` (lists of tool names) choose what the model sees. A trusted project can have its own `.codex/config.toml`. Reference: [Codex MCP documentation](https://learn.chatgpt.com/docs/extend/mcp).

ChatGPT on the web only connects to remote servers over HTTP: see [mcp-remote.md](mcp-remote.md). In the local mode your Progeta session stays on your computer.

### Google Antigravity

Add the server to `~/.gemini/config/mcp_config.json` (all projects) or to `.agents/mcp_config.json` in a workspace:

```json
{
  "mcpServers": {
    "progeta": { "command": "/full/path/to/progeta", "args": ["mcp"] }
  }
}
```

The location has changed between versions (older ones used `~/.gemini/antigravity/mcp_config.json`). To be sure you edit the right file, open it from the application's MCP servers page (*View raw config*). Then refresh the server list there. `disabledTools` (a list of tool names) hides tools from the agent. Reference: [Antigravity MCP documentation](https://antigravity.google/docs/mcp/).

### Gemini CLI

```bash
gemini mcp add -s user progeta progeta mcp
gemini mcp list
```

This writes `~/.gemini/settings.json`. Gemini CLI does not start MCP servers in folders you have not marked as trusted: the server then shows as *Disabled*. Do not use `--trust`: it skips every confirmation.

### Cursor, VS Code and others

- **Cursor:** `~/.cursor/mcp.json` (or `.cursor/mcp.json` in a project), with the same `mcpServers` block as Claude Desktop.
- **VS Code:** `.vscode/mcp.json`; the top-level key is `servers`:

  ```json
  {
    "servers": {
      "progeta": { "type": "stdio", "command": "progeta", "args": ["mcp"] }
    }
  }
  ```
- **Anything else:** a stdio server, with command `progeta` and argument `mcp`.

## Tools

| Tool | Command | Access | What it does |
|---|---|---|---|
| `progeta_auth_status` | `auth status` | read | Whether you are logged in, how, and whether the session can renew itself. |
| `progeta_auth_whoami` | `auth whoami` | read | The Progeta user of the current session. |
| `progeta_timesheet_month` | `timesheet month` | read | Hours worked in a month against what is expected, and what is missing. |
| `progeta_timesheet_missing` | `timesheet missing` | read | Days of the month (up to today) with fewer hours than expected. |
| `progeta_timesheet_days` | `timesheet days` | read | Hours per day, including days with nothing registered (working days only). |
| `progeta_timesheet_entries` | `timesheet entries` | read | Every registered entry: day, hours, customer, project, order, activity. |
| `progeta_absences_balance` | `absences balance` | read | Remaining vacation, leave and objective hours. |
| `progeta_absences_list` | `absences list` | read | Your absence requests, with their status (newest first). |
| `progeta_absences_types` | `absences types` | read | Absence types of your company, with the id Progeta uses (read from the request form). |
| `progeta_absences_team` | `absences team` | read | Absences of your colleagues, from the company holiday plan (what the site shows you). |
| `progeta_absences_request` | `absences request` | **write** | Request vacation or leave (EXPERIMENTAL: the submit endpoint is not fully verified). |
| `progeta_doctor` | `doctor` | read | Check the local setup and, unless --offline, the login and every page the CLI reads. |

Tool parameters are the options of the command without dashes: `--dry-run` is `dry_run`. Every tool also accepts `fields`, a comma-separated list of the output fields to keep. `progeta mcp --list-tools` prints the complete schemas.

Left out on purpose:

| Command | Why |
|---|---|
| `auth keepalive` | runs until stopped |
| `auth login` | interactive, for the user only |
| `auth logout` | for the user only |
| `auth refresh` | starts a browser; expired sessions are already renewed when possible |
| `auth service` | installs a system service |
| `config init` | writes the local configuration |
| `config show` | local setup |

Expired browser sessions are still renewed automatically when that is possible.

## How it works

```
client (Claude, Codex, ...)  ──stdio, JSON-RPC──▶  progeta mcp  ──child process──▶  progeta --format json <command>
```

- The tool list is generated from the commands themselves, so names, types, defaults and help always match the CLI. Which commands become tools is an explicit list in [`mcp_tools.py`](../src/progeta_cli/mcp_tools.py).
- Each call runs the real CLI in a child process and returns its JSON. Configuration, policy, validation and stored login are the ones you already use in the terminal.
- A failed call is returned as a tool error with the usual JSON object (`exitCode`, `reason`, `message`, `hint`).
- Calls run one at a time, because they share one web session.
- The server also gives the client short instructions, with the same rules as the skill.

| Option | Meaning |
|---|---|
| `--read-only` | Expose only the reading tools, and block writes |
| `--timeout SECONDS` | Stop a call after this long (default 120) |
| `--list-tools` | Print the tools as JSON and exit |
| `--http`, `--host`, `--port` | Serve over HTTP: see [mcp-remote.md](mcp-remote.md) |

## Safety

- **Writes need two things.** A tool that changes data does nothing until it is called with `yes=true`; `dry_run=true` returns the exact request without sending it. The model sets `yes` itself, so **keep your client asking you before it runs these tools**: that is where you, and not the model, approve.
- **`--read-only`** removes every writing tool and also sets `PROGETA_READ_ONLY=1` for the commands. Use it whenever you only need to ask questions: `progeta mcp --read-only`.
- **`progeta_absences_request` has never been tested against a real submission**, exactly like the command. Check the result in Progeta.
- **No local files.** No tool parameter takes a path, so a model without a shell cannot use this server to read or write your files.
- **Options cannot be smuggled in.** Values are passed as `--flag=value` or after `--`, without a shell.
- **Secrets stay out of the conversation.** Signing in is not a tool, and no tool returns tokens or cookies.
- **What the model reads goes to its provider.** Tool results become part of the conversation, as with any MCP server. This includes your colleagues' absences, if you ask for them.

## Troubleshooting

| Problem | What to do |
|---|---|
| The client says the server failed to start, or "command not found" | Use the full path of `progeta` (see [Install](#install)). Run `progeta mcp --list-tools` in a terminal to see the error. |
| `missingDependency` | The `mcp` extra is missing: run the install command above again with `--force`. |
| It works in the terminal, but not in the client | Clients pass only a few environment variables to servers. Set yours (`PROGETA_URL`, proxies, `REQUESTS_CA_BUNDLE`) in the `env` block of the server entry, or put them in the config file. |
| `exitCode: 2` | The login is missing or expired: run `progeta auth login --token` in a terminal. No restart is needed. |
| Calls time out | Raise `--timeout`, and the client's own limit (`tool_timeout_sec` in Codex). |
| `progeta mcp` in a terminal seems to hang | It is waiting for a client. Press Ctrl-C. |
