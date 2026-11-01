# Login and keeping the session alive

Progeta signs people in with **SAML 2.0 and Google Workspace** (`GET /` -> `/saml/sso` -> Google -> `/saml/acs`), then keeps a PHP session in the `PHPSESSID` cookie. A command-line client cannot produce the signed SAML assertion Google issues, so, unlike a plain OAuth app, it cannot log in by itself. `progeta` solves it in three layers.

## 1. Log in: `progeta auth login`

| Method | How | Lasts |
|---|---|---|
| `--token` (**recommended, verified**) | Create a personal access token in Progeta (`/user/user-tokens`, choose a long expiry), copy it and pipe it in: `wl-paste \| progeta auth login --token` (or `xclip -o -selection clipboard`, `pbpaste`). Progeta accepts it as the **`x-api-key`** header, on the web endpoints the CLI uses as well as `/api/v1/*`; `Authorization: Bearer` is rejected (401). | Until the token expires. No Google, no Chrome |
| `--browser` | Starts a **dedicated Chrome profile** (`~/.local/state/progeta-cli/browser-profile`, never your everyday profile), opens Progeta, you sign in with Google. The CLI polls the DevTools protocol (on `127.0.0.1`, port chosen by Chrome) until a `PHPSESSID` that Progeta accepts shows up, stores it, and closes Chrome. | Session only; headless renewal depends on Google keeping that profile signed in (see below) |
| `--cdp http://127.0.0.1:9222` | Reads the cookie from a Chrome you started yourself with `--remote-debugging-port=9222`, already logged in to Progeta. Only the Progeta host's cookies are read. | Session only |
| `--cookie` | Paste the value of the `PHPSESSID` cookie (stdin or `PROGETA_SESSION_COOKIE`). | Session only |

Run login commands from a normal terminal, or with `!` in Claude Code **piping the secret on stdin** (those commands have no TTY, so no hidden prompt). Never put a token on the command line.

No password is ever requested or stored. Secrets go to `~/.local/state/progeta-cli/session.json` (`0600`, atomic write). With `PROGETA_SESSION_COOKIE` or `PROGETA_TOKEN` set, nothing is written to disk.

## 2. The token needs no keeping alive

A token is not a session: it does not idle out. When it expires or is revoked, commands fail with `sessionExpired` and `auth status` tells you to create a new one.

## 3. The browser fallback: sessions

Progeta signs a browser in with **SAML 2.0 and Google Workspace**; the result is a PHP session in the `PHPSESSID` cookie. A CLI cannot produce the assertion Google signs, so, unlike Interacta (which has an endpoint that exchanges any Google OAuth token for its own), Progeta can only be entered through a browser that has a valid *Google web session*. Therefore the browser path is fragile:

- **Rolling cookie and keep-alive.** Every command saves a rotated `PHPSESSID`. `progeta auth keepalive [--interval 600]` pings `GET /user/ws/auth/loggeduser` (`--once` for cron, exit 2 if dead); `progeta auth service [--write]` prints a systemd user unit. The server-side lifetime is unmeasured.
- **Silent renewal.** When a command finds the session dead and the browser profile exists, it renews once headlessly and retries (`auth refresh` does it on demand). **This only works if the dedicated profile stays signed in to Google.** In our test on the author's Workspace account it did **not**: the profile kept no Google sign-in cookies after Chrome closed, so Google asked to sign in again (`loginTimeout`). The tool sets "continue where you left off" in the profile to keep session cookies; whether that is enough depends on your Workspace's session policy. Prefer the token.

## Checks

```bash
progeta auth status            # loggedIn, method, lastOk, canRenewHeadless (never prints secrets)
progeta auth whoami
progeta doctor
progeta auth logout [--forget-browser]
```

Set the browser with `PROGETA_BROWSER=/path/to/chrome` if it is not on `PATH`. If the profile is already open in another Chrome, close that window first.
