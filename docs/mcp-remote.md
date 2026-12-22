# Remote MCP server

`progeta mcp --http` serves the same tools as [MCP mode](mcp.md) over HTTP, so the CLI can run on a server and be used from clients that cannot start a local program: claude.ai, ChatGPT, a phone, another computer. It is built on [FastMCP](https://gofastmcp.com/).

If your client runs on your own computer, you do not need this: [the local mode](mcp.md) is simpler and safer.

- [Read this first](#read-this-first)
- [Try it on your computer](#try-it-on-your-computer)
- [Put it on a server](#put-it-on-a-server)
- [Credentials on the server](#credentials-on-the-server)
- [Authentication](#authentication)
- [Connect a client](#connect-a-client)
- [Reference](#reference)
- [Troubleshooting](#troubleshooting)

## Read this first

**One server, one person.** Every call uses the credentials stored on the server. Whoever can call the tools acts as you: it reads your timesheets and absences, and your colleagues' absences, and, unless you prevent it, asks for leave in your name. Do not share a server with colleagues; each person runs their own.

Because of that:

- Without authentication the server only listens on your computer. It refuses to start on any other address, or with a public URL.
- Start with `--read-only`, as in the examples below. Leave it out only when you want to write from remote clients too: writes still need `yes=true` and follow the same policy, but it is the client that decides whether to ask you.
- Use HTTPS. The server itself speaks plain HTTP and expects a reverse proxy, or your hosting platform, to add TLS.
- The server holds your credentials, so protect it like the computer you use every day.
- This is company data: ask whether it may pass through a server of yours.

## Try it on your computer

```bash
pipx install --force "progeta-cli[remote]"
progeta mcp --http
```

This serves `http://127.0.0.1:8000/mcp`, without authentication, to programs on this computer only. `http://127.0.0.1:8000/health` answers `{"status":"ok"}`.

## Put it on a server

You need a machine with Docker and a domain name that points to it. The repository has a `Dockerfile`; [Caddy](https://caddyserver.com/) gets the TLS certificate by itself.

**1. Settings.** Create `mcp.env`, readable only by you (`chmod 600 mcp.env`):

```bash
PROGETA_MCP_PUBLIC_URL=https://progeta.example.com
# the output of: openssl rand -hex 32
PROGETA_MCP_TOKEN=...
PROGETA_URL=https://yourcompany.progeta.com
PROGETA_TOKEN=...
```

**2. `compose.yaml`**, next to it:

```yaml
services:
  progeta:
    build: https://github.com/lore2601/progeta-cli.git
    command: ["--read-only"]
    env_file: mcp.env
    volumes: ["data:/data"]
    restart: unless-stopped
    read_only: true
    tmpfs: ["/tmp"]
    cap_drop: ["ALL"]
    security_opt: ["no-new-privileges:true"]
  caddy:
    image: caddy:2
    command: caddy reverse-proxy --from progeta.example.com --to progeta:8000
    ports: ["80:80", "443:443"]
    volumes: ["caddy:/data"]
    restart: unless-stopped
volumes:
  data:
  caddy:
```

**3. Start it** and check that strangers are kept out:

```bash
docker compose up -d --build
curl https://progeta.example.com/health                                    # {"status":"ok"}
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://progeta.example.com/mcp   # 401
```

**Without Docker:** install the `remote` extra as above, set the same variables, run `progeta mcp --http` under systemd or similar, and point your reverse proxy at `127.0.0.1:8000`.

**On a hosting platform** (Cloud Run, Fly.io, Render...): deploy the `Dockerfile`, add the arguments `--port N` if the platform expects a port other than 8000, and store the variables as secrets. You need one persistent disk on `/data` if the CLI or OAuth keeps state there, and a single instance: the protection against duplicate writes works within one process. Health checks must send your public name, or `localhost`, as `Host`.

**Several of these CLIs on one machine:** give each its own name (`progeta.example.com`, `other.example.com`) and its own token.

## Credentials on the server

Nothing to copy: use a personal access token, which you create at `<your Progeta>/user/user-tokens`, as `PROGETA_TOKEN` in `mcp.env`. Create one only for the server, so that you can revoke it alone. The browser login is not suitable: the image has no browser.

To run any command of the CLI on the server, use `docker compose exec progeta progeta ...`.

## Authentication

Choose one, or set both: then either is accepted.

### A token

`PROGETA_MCP_TOKEN` is a secret of at least 32 characters that clients send as `Authorization: Bearer ...`. It is the simplest choice for Claude Code, Codex, Antigravity, Gemini CLI, Cursor and VS Code. To revoke it, change it and restart.

### Sign in with Google or GitHub

claude.ai and ChatGPT expect an OAuth login. The server offers one and lets in **only the accounts you list**; anyone else can sign in with Google or GitHub, but every call is refused.

| Variable | Value |
|---|---|
| `PROGETA_MCP_OAUTH` | `google` or `github` |
| `PROGETA_MCP_OAUTH_CLIENT_ID`, `PROGETA_MCP_OAUTH_CLIENT_SECRET` | from the OAuth application you create, see below |
| `PROGETA_MCP_ALLOWED_USERS` | Google: your e-mail address. GitHub: your user name or, better, your numeric id (`https://api.github.com/users/NAME`), which cannot pass to someone else if you rename the account. Separate several with commas |
| `PROGETA_MCP_PUBLIC_URL` | the public address, `https://`, without a path |

- **GitHub:** *Settings → Developer settings → OAuth Apps → New OAuth App*. Authorization callback URL: `https://progeta.example.com/auth/callback`.
- **Google:** [Google Cloud console](https://console.cloud.google.com/auth/clients) → *Create client* → *Web application*. Authorized redirect URI: `https://progeta.example.com/auth/callback`. This is a new client, only for signing in to this server.

The first time, the server shows a page that names the application asking for access. Approve it only if you have just started the connection yourself. The state of these logins is stored, encrypted, in `/data/fastmcp`. Removing an account from the list takes effect at the next restart.

## Connect a client

The address is always `https://progeta.example.com/mcp`.

### Claude Code

```bash
claude mcp add --scope user --transport http progeta https://progeta.example.com/mcp \
  --header "Authorization: Bearer $PROGETA_MCP_TOKEN"
```

With OAuth, leave out `--header`, then run `/mcp` in a session and choose to authenticate.

### claude.ai, Claude Desktop and mobile

Add a custom connector in the *Connectors* settings and paste the address; the sign-in page opens when you connect. Use OAuth: the form may also offer request headers for a token, but not everywhere. The connection starts from Anthropic's servers, so the address must be reachable from the internet. Reference: [authentication for connectors](https://claude.com/docs/connectors/building/authentication).

### ChatGPT

Turn on developer mode in the settings, create a connector with the address above and choose OAuth. ChatGPT does not accept a fixed token. The menus change often and depend on the plan.

### OpenAI Codex

```bash
export PROGETA_MCP_TOKEN=...
codex mcp add progeta --url https://progeta.example.com/mcp --bearer-token-env-var PROGETA_MCP_TOKEN
```

Codex reads the variable each time it starts, so set it in your shell profile. With OAuth, leave out `--bearer-token-env-var` and run `codex mcp login progeta`.

### Google Antigravity

In `~/.gemini/config/mcp_config.json` (see [mcp.md](mcp.md#google-antigravity) about the location):

```json
{
  "mcpServers": {
    "progeta": {
      "serverUrl": "https://progeta.example.com/mcp",
      "headers": { "Authorization": "Bearer YOUR_TOKEN" }
    }
  }
}
```

### Gemini CLI

```bash
gemini mcp add -s user --transport http -H "Authorization: Bearer $PROGETA_MCP_TOKEN" progeta https://progeta.example.com/mcp
```

### Cursor, VS Code and others

- **Cursor** (`~/.cursor/mcp.json`): `"progeta": { "url": "https://progeta.example.com/mcp", "headers": { "Authorization": "Bearer YOUR_TOKEN" } }` inside `mcpServers`.
- **VS Code** (`.vscode/mcp.json`): the same with `"type": "http"`, inside `servers`.
- **Anything else:** transport "streamable HTTP", with a bearer token or OAuth.

These files then contain the token: do not commit them.

## Reference

| Option | Meaning |
|---|---|
| `--http` | Serve over HTTP |
| `--host ADDRESS` | Address to listen on (default `127.0.0.1`; `0.0.0.0` in the container) |
| `--port N` | Port (default 8000) |
| `--read-only` | Expose only the reading tools, and block writes |
| `--timeout SECONDS` | Stop a call after this long (default 120) |

Secrets are read only from environment variables, because other users of a machine can see command lines. The commands that the server runs do not receive the `PROGETA_MCP_*` variables.

```
client ──HTTPS──▶ reverse proxy ──HTTP──▶ progeta mcp --http ──child process──▶ progeta --format json <command>
                                          (authentication)
```

- [`mcp_http.py`](../src/progeta_cli/mcp_http.py) adds FastMCP's HTTP transport and authentication; the tools and the way they run are those of [the local mode](mcp.md#how-it-works).
- Sessions are stateless: clients do not need to reconnect after a restart.
- With a public URL set, requests for other host names, or from other web origins, are refused.
- At most eight commands run at the same time.

## Troubleshooting

| Problem | What to do |
|---|---|
| `unsafeOrInvalidSetup` at start | The message says which variable is missing or wrong. |
| `missingDependency` | Install the `remote` extra, not only `mcp`. |
| `401` | The token is wrong, or the account that signed in is not in `PROGETA_MCP_ALLOWED_USERS`. |
| `421 Misdirected Request` | The `Host` header is not the one of `PROGETA_MCP_PUBLIC_URL`. Fix the variable, or make the proxy pass the original host. |
| `redirect_uri` error from Google or GitHub | The callback in their settings must be exactly your public URL followed by `/auth/callback`. |
| `exitCode: 2` in a tool result | The login on the server is missing or expired: see [Credentials on the server](#credentials-on-the-server). |
| Long calls are cut off | Raise the read timeout of the proxy, and `--timeout`. |
