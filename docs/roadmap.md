# Roadmap

Planned, in rough order. Items marked (?) depend on what the real site allows.

- Run every command once against the real site and turn the first real answers (trimmed, anonymised) into fixtures.
- Measure the session lifetime; make the keep-alive interval a recommendation instead of a guess.
- `timesheet set DATE HOURS --order ...` to register hours (`POST .../dailydata/{day}/{voceid}/update`), with `guard_write`, `--dry-run` and a re-read to confirm (?).
- Cancel an absence request (`del_richiesta_id`) (?).
- **Test `absences request` for real** (with an absence the user then cancels), parse its answer and detect validation errors.
- JSON source for vacation/leave balances in `/api/v1/*` instead of HTML scraping (?).
- Access-token login once the header scheme is verified (`auth login --token`).
- macOS/Windows notes for the dedicated Chrome profile and a launchd/Task Scheduler recipe for `keepalive`.
- MCP server wrapper over the same client.
