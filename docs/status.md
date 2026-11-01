# What is verified, and what is not

The endpoints and page layouts come from a **read-only reconnaissance** of the author's company tenant with a logged-in browser; no password was used, no hours were written, no absence was requested. Progeta has no public API documentation.

| Feature | Basis | Status |
|---|---|---|
| `timesheet *` | `GET /project/ws/timesheet/perioddata`, `GET /core/ws/time/get-days-by-month-range`, portlet `./incomplete-timesheet`. | **Run against the real site**: month totals, the working-day calendar and the portlet figure agree with what the web UI shows. |
| `absences balance`, `absences list` | Server-rendered HTML of `/project/holidays_user`. | **Run against the real site**: balances and the list of requests (approved and pending) parse correctly. |
| `absences team` | `GET /project/holidays?filter[date_from_ita]&filter[date_to_ita]` (server-rendered grid; two columns per day, cells `TeeHolidaysPlanned` / `TeeHolidaysRequested`). | **Run against the real site**: the periods of the whole company plan parse, and the author's own absences match the web UI. Meaning of `hours` on partial days and of `planned` vs approved is inferred from the page, not documented. |
| `absences request` | Form `GET /project/extras/richiesta_ferie/new`, `POST /project/extras/richiesta_ferie/insert/`, field names read from the form. | **NOT TESTED**: never submitted for real (only `--dry-run`, which sends nothing); the answer is not parsed and the form may need adjustments for other companies. Always `--dry-run` first and check `absences list --pending` in the web app. Absence types and their ids are read live from the form, not hard-coded. |
| `auth login --browser`, `refresh` (fallback) | Chrome + DevTools protocol. The cookie-reading, polling and renewal were tested against a **real headless Chrome and a local fake site** (`tests/test_auth.py`). | Interactive login confirmed on the real site. **Silent renewal did not work** on the author's Google Workspace (Google signed the dedicated profile out); use the token. |
| `auth login --token` | Token created in `/user/user-tokens`. | **Verified on the real site**: `x-api-key` works on `loggeduser`, `perioddata`, the absences page and `/api/v1/users`; `Authorization: Bearer` gives 401/403. |
| Keep-alive | `GET /user/ws/auth/loggeduser` as the ping. | Whether it extends the session, and the session lifetime, are **unmeasured**. |

First run on the real site:

```bash
wl-paste | progeta auth login --token     # token from Progeta > Access Tokens
progeta doctor            # every line should be ok
progeta timesheet month   # compare with the Progeta homepage
```

If `doctor` reports `unexpectedResponse`, the site differs from the reconnaissance: please open an issue with the *shape* of the answer (never cookies or personal data).

## Known limits

- `balanceHours` is net; Progeta's "ore da consuntivare" portlet counts only short days (`portletHours`). They legitimately differ.
- Your own timesheet and absences, plus colleagues' absences as shown by the company holiday plan. Writing hours (`dailydata/.../update`) and approving requests are out of scope for now.
- Remaining vacation/leave are Progeta's projection to 31 December, net of planned absences; the payslip is the reference.
