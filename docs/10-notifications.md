# Notifications and the audit log screen

## Events
| Event | Who is notified | Message contains | Dedupe key |
|---|---|---|---|
| A SUBMIT is graded (DONE) | the student | problem title and verdict label | `graded:<submission id>` |
| A SUBMIT fails on our side (FAILED_INTERNAL) | the student | title and "not a verdict on your code" | `failed:<submission id>` |
| A reviewer comments on a submission | the submission's owner (not the commenter) | problem title | `comment:<submission id>` |
| An AI explanation is approved | the submission's owner (not the reviewer) | problem title | `approved:<explanation id>` |

Run results are shown live and do not notify. A rejection is silent.

| Rule | Why |
|---|---|
| The graded notification is saved in the same transaction as the DONE status | A retried job cannot notify twice, and a crash cannot notify without a verdict |
| Every notification is created in a savepoint and failures are logged and ignored | A notification problem can never change a verdict, a comment or a review |
| A partial unique index allows one UNREAD notification per (user, dedupe_key) | Ten comments on one submission give one notification until it is read |
| Messages hold a title and a verdict label only; titles are cleaned (control characters, length) | No code, test data, outputs or reviewer names can leak |
| `link` must be an internal path (database CHECK, service check, and the frontend only navigates inside the app) | No open redirect (https://..., //host, javascript:) |
| Only the owner can read or mark a notification; others get the same 404 as for a missing id, plus an audit row | Existence of ids leaks nothing |
| The bell checks the unread count every 30 s while the tab is visible | Simple and cheap; WebSockets would be more work than this feature needs |

Limitation: when the recovery loop gives up on a stuck submission (after 3 attempts) it does not notify the student. The student sees the failed state on the submission page. Old notifications are never deleted yet.

## Audit log screen (Admin)
`GET /admin/audit-logs` now joins the user's email (a LEFT JOIN, so rows without a user, such as a login with an unknown email, still appear). `GET /admin/audit-logs/actions` lists the distinct actions for the filter. Filters: action, outcome, date range, user id. A Denied filter shows security events.
