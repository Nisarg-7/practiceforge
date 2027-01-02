# Login limits and CSV exports

## Login brute-force protection
Every login attempt (successful or not) is counted in Redis, per minute:
- per client IP address: `RATE_LIMIT_LOGIN_PER_IP_PER_MINUTE` (default 30)
- per email address: `RATE_LIMIT_LOGIN_PER_EMAIL_PER_MINUTE` (default 10)

Over the limit the API answers `429` with `Retry-After`, before any password work is done.

| Rule | Why |
|---|---|
| The email limit applies to any email, real or not, with the same message | The limit cannot be used to find out which accounts exist |
| Only a SHA-256 hash of the email is used in Redis keys | Redis never holds raw addresses |
| The correct password is also refused while an address is limited | A guessing attacker gains nothing by being right during the block |
| The first denial of each window is audited (`auth.login_rate_limited`) | One row per window, so the audit log cannot be flooded |
| Redis down gives 503 (fail closed) | A broken safety system must not silently remove the protection |

Known limitations: (1) Anyone can lock a victim's login for up to a minute by repeating their email. That is the price of per-email limits, and the IP limit still applies. (2) The IP is the address the API sees. Behind a reverse proxy every user would share the proxy's address, so the hosted deployment must either trust a proxy header or relax the IP limit. (3) Registration is not rate limited yet.

## CSV exports
| Export | Who | Limit | Audit action |
|---|---|---|---|
| `GET /analytics/report.csv` | the student, own data only | 5,000 rows (newest kept) | `report.export` |
| `GET /admin/audit-logs/export.csv` | Admin | 10,000 rows, newest first, same filters as the list | `audit.export` |

| Rule | Why |
|---|---|
| Every TEXT cell that starts with `=`, `+`, `-`, `@`, tab or carriage return gets a leading `'` | Spreadsheet formula injection: titles and emails are user-controlled and could run as formulas in Excel. Numbers are written as numbers |
| The student endpoint has no user id parameter | A student cannot request anyone else's data |
| Files are built in memory with a row cap | Bounded memory, and no database session kept open while streaming |
| `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, attachment filename is a constant | Personal data must not be cached, and user input never reaches a header |
| The browser downloads through the API client (token in a header, never in a URL) | Tokens stay out of URLs, history and logs |
