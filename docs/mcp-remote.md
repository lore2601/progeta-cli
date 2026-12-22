# Remote MCP server

`progeta mcp --http` serves the same tools as [MCP mode](mcp.md) over HTTP, so the CLI can run on a server and be used from clients that cannot start a local program: claude.ai, ChatGPT, a phone, another computer. It is built on [FastMCP](https://gofastmcp.com/).

If your client runs on your own computer, you do not need this: [the local mode](mcp.md) is simpler and safer.

- [Read this first](#read-this-first)
- [Try it on your computer](#try-it-on-your-computer)
- [Put it on a server](#put-it-on-a-server)
- [Whose credentials](#whose-credentials)
- [Authentication](#authentication)
- [Connect a client](#connect-a-client)
- [Reference](#reference)
- [Troubleshooting](#troubleshooting)

## Read this first

**The server never uses stored credentials.** Each person sends their own Progeta token with every request, from the settings of their client. This is enforced in the code, and tested: logins saved on that machine, in files or in variables, are not passed to the commands, and every call starts from an empty directory.

Also:

- Without authentication the server only listens on your computer. It refuses to start on any other address, or with a public URL.
- Start with `--read-only`, as in the examples below. Leave it out only when you want to write from remote clients too: writes still need `yes=true` and follow the same policy, but it is the client that decides whether to ask you.
- Use HTTPS. The server itself speaks plain HTTP and expects a reverse proxy, or your hosting platform, to add TLS.
- The token passes through the server, which does not store it. Whoever controls the machine could still intercept it: choose it accordingly.
- This is company data: ask whether it may pass through a server of yours.

## Try it on your computer

```bash
pipx install --force "progeta-cli[remote]"
progeta mcp --http
```

This serves `http://127.0.0.1:8000/mcp`, without authentication, to programs on this computer only; callers must still send their own tokens. `http://127.0.0.1:8000/health` answers `{"status":"ok"}`.

## Put it on a server

You need a machine with Docker and a domain name that points to it. The repository has a `Dockerfile`; [Caddy](https://caddyserver.com/) gets the TLS certificate by itself.

**1. Settings.** Create `mcp.env`, readable only by you (`chmod 600 mcp.env`):

```bash
PROGETA_MCP_PUBLIC_URL=https://progeta.example.com
# the output of: openssl rand -hex 32
PROGETA_MCP_TOKEN=...
PROGETA_URL=https://yourcompany.progeta.com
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

**On a hosting platform** (Cloud Run, Fly.io, Render...): deploy the `Dockerfile`, add the arguments `--port N` if the platform expects a port other than 8000, and store the variables as secrets. A persistent disk on `/data` is needed only with OAuth. Use a single instance. Health checks must send your public name, or `localhost`, as `Host`.

**Several of these CLIs on one machine:** give each its own name (`progeta.example.com`, `other.example.com`).

## Whose credentials

Those that each caller sends, and nobody else's: a personal access token, created at `<your Progeta>/user/user-tokens`, in the header `X-Progeta-Token`. Do not put a token in `mcp.env` or sign in on the server: it would not be used. The server only decides the address, `PROGETA_URL`.

## Authentication

This decides who may use the server, not whose data they see: that depends on the tokens they send. Choose one, or set both: then either is accepted, and whoever has the token is not checked against the list.

### A token

`PROGETA_MCP_TOKEN` is a secret of at least 32 characters (`openssl rand -hex 32`) that clients send as `Authorization: Bearer ...`. It is the simplest choice for Claude Code, Codex, Antigravity, Gemini CLI, Cursor and VS Code. To revoke it, change it and run `docker compose up -d`.

### Sign in with Google or GitHub

Use this instead of a shared token when several people use the server. It lets in **only the accounts you list**; anyone else can sign in with Google or GitHub, but every call is refused.

| Variable | Value |
|---|---|
| `PROGETA_MCP_OAUTH` | `google` or `github` |
| `PROGETA_MCP_OAUTH_CLIENT_ID`, `PROGETA_MCP_OAUTH_CLIENT_SECRET` | from the OAuth application you create, see below |
| `PROGETA_MCP_ALLOWED_USERS` | who may use the server, separated by commas. Google: e-mail addresses. GitHub: user names or, better, numeric ids (`https://api.github.com/users/NAME`), which cannot pass to someone else if an account is renamed |
| `PROGETA_MCP_PUBLIC_URL` | the public address, `https://`, without a path |

- **GitHub:** *Settings → Developer settings → OAuth Apps → New OAuth App*. Authorization callback URL: `https://progeta.example.com/auth/callback`.
- **Google:** [Google Cloud console](https://console.cloud.google.com/auth/clients) → *Create client* → *Web application*. Authorized redirect URI: `https://progeta.example.com/auth/callback`.

The first time, the server shows a page that names the application asking for access. Approve it only if you have just started the connection yourself. The state of these logins is stored, encrypted, in `/data/fastmcp`. Changes to the list take effect when the container is created again (`docker compose up -d`).

## Connect a client

The address is always `https://progeta.example.com/mcp`.

### Claude Code

```bash
claude mcp add --scope user --transport http progeta https://progeta.example.com/mcp \
  --header "Authorization: Bearer $PROGETA_MCP_TOKEN" \
  --header "X-Progeta-Token: $PROGETA_TOKEN"
```

With OAuth, leave out the `Authorization` header, then run `/mcp` in a session and choose to authenticate.

### claude.ai and ChatGPT

Each caller must send their own tokens in HTTP headers. ChatGPT has no place for them, so it cannot use this server. claude.ai can only where its connector form offers request headers. Use one of the other clients, or [the local mode](mcp.md) with Claude Desktop.

### OpenAI Codex

In `~/.codex/config.toml`:

```toml
[mcp_servers.progeta]
url = "https://progeta.example.com/mcp"
bearer_token_env_var = "PROGETA_MCP_TOKEN"
env_http_headers = { "X-Progeta-Token" = "PROGETA_TOKEN" }
```

The values are names of variables, which Codex reads each time it starts: set them in your shell profile. With OAuth, leave out `bearer_token_env_var` and run `codex mcp login progeta`.

### Google Antigravity

In `~/.gemini/config/mcp_config.json` (see [mcp.md](mcp.md#google-antigravity) about the location):

```json
{
  "mcpServers": {
    "progeta": {
      "serverUrl": "https://progeta.example.com/mcp",
      "headers": {
        "Authorization": "Bearer SERVER_TOKEN",
        "X-Progeta-Token": "YOUR_PROGETA_TOKEN"
      }
    }
  }
}
```

### Gemini CLI, Cursor, VS Code and others

The same headers, with these differences:

- **Gemini CLI** (`~/.gemini/settings.json`): `httpUrl` instead of `serverUrl`.
- **Cursor** (`~/.cursor/mcp.json`): `url`.
- **VS Code** (`.vscode/mcp.json`): `url`, with `"type": "http"`, inside `servers` instead of `mcpServers`.
- **Anything else:** transport "streamable HTTP".

These files then contain secrets: do not commit them.

## Reference

| Option | Meaning |
|---|---|
| `--http` | Serve over HTTP |
| `--host ADDRESS` | Address to listen on (default `127.0.0.1`; `0.0.0.0` in the container) |
| `--port N` | Port (default 8000) |
| `--read-only` | Expose only the reading tools, and block writes |
| `--timeout SECONDS` | Stop a call after this long (default 120) |

Secrets are read only from environment variables, because other users of a machine can see command lines. The commands that the server runs receive neither the `PROGETA_MCP_*` variables nor any credential of the server: only `PROGETA_URL`, `PROGETA_DAILY_HOURS`, `PROGETA_TOKEN_HEADER`, `PROGETA_READ_ONLY` and the policy in `config.toml`.

```
client ──HTTPS──▶ reverse proxy ──HTTP──▶ progeta mcp --http ──child process──▶ progeta --format json <command>
                                          (authentication)
```

- [`mcp_tools.py`](../src/progeta_cli/mcp_tools.py) (`REMOTE`) says what may pass to the commands: anything not listed is dropped.
- [`mcp_http.py`](../src/progeta_cli/mcp_http.py) adds FastMCP's HTTP transport and authentication; the way tools run is that of [the local mode](mcp.md#how-it-works).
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
| `credentialsRequired` | The header is missing: see [Whose credentials](#whose-credentials). |
| `exitCode: 2` | Progeta rejected your token, or `PROGETA_URL` is not set on the server. |
| Long calls are cut off | Raise the read timeout of the proxy, and `--timeout`. |
