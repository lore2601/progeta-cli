# Setting up progeta

```bash
pipx install git+https://github.com/lore2601/progeta-cli     # or: uv tool install ...
export PROGETA_URL=https://yourcompany.progeta.com            # or set `url` in config.toml
# In Progeta create a token at /user/user-tokens (long expiry) and copy it, then:
wl-paste | progeta auth login --token     # or xclip -o -selection clipboard / pbpaste
progeta doctor
```

`progeta doctor --offline` only checks local files (session, Chrome, browser profile).

## Your company

There is no default site: tell the CLI your company's Progeta once, with `PROGETA_URL=https://yourcompany.progeta.com` or `url = "..."` in the config file (`progeta config init`). Only `https://*.progeta.com` is accepted. A stored login remembers its address.

## Optional: config file

```bash
progeta config init     # writes ~/.config/progeta-cli/config.toml
```

```toml
[defaults]
# format = "auto"
url = "https://yourcompany.progeta.com"   # required
# daily_hours = 8          # expected hours per working day

[policy]
# read_only = false        # true blocks `absences request`

[session]
# keepalive_interval = 600
```

## Environment variables

`PROGETA_URL`, `PROGETA_FORMAT`, `PROGETA_DAILY_HOURS`, `PROGETA_READ_ONLY`, `PROGETA_CONFIG`, `PROGETA_CONFIG_DIR`, `PROGETA_STATE_DIR`, `PROGETA_SESSION_FILE`, `PROGETA_SESSION_COOKIE`, `PROGETA_TOKEN`, `PROGETA_TOKEN_HEADER`, `PROGETA_BROWSER`.

## Keep it alive in the background (Linux)

```bash
progeta auth service --write       # writes ~/.config/systemd/user/progeta-keepalive.service
systemctl --user daemon-reload && systemctl --user enable --now progeta-keepalive
```

Or from cron: `*/15 * * * * progeta auth keepalive --once`.
