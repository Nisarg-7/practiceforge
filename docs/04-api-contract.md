# API Contract (v1, draft)

Base path: `/api/v1`. JSON everywhere. Auth: `Authorization: Bearer <access_token>`.
Roles: S = Student, I = Instructor, A = Admin. "Own" means object-level check.

## Auth
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | /auth/register | public | Creates a Student only |
| POST | /auth/login | public | Returns access and refresh tokens |
| POST | /auth/refresh | public (refresh token) | Rotates the refresh token |
| POST | /auth/logout | any | Revokes the refresh token |
| GET | /users/me | any | Current user profile |

## Admin
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /admin/users | A | List users |
| PATCH | /admin/users/{id}/role | A | Change role (audited) |
| GET | /admin/audit-logs | A | Filters: user, action, date |
| GET | /admin/sandbox/health | A | Docker, image and container status; `?smoke=true` runs a real container |

## Problems
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /problems | any | Filters: difficulty, topic; paginated |
| GET | /problems/{id} | any | Hidden tests never included for S |
| POST | /problems | I, A | Author set from token |
| PUT | /problems/{id} | I (own), A | |
| DELETE | /problems/{id} | I (own), A | |
| POST | /problems/{id}/test-cases | I (own), A | |
| PUT | /test-cases/{id} | I (own), A | |
| DELETE | /test-cases/{id} | I (own), A | |
| GET | /topics | any | |

## Submissions
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | /problems/{id}/run | any | Visible tests; returns 202 + submission id |
| POST | /problems/{id}/submit | any | All tests; returns 202; rate limited |
| GET | /submissions | S (own), I (own problems), A | Paginated |
| GET | /submissions/{id} | owner, I (own problem), A | Includes per-test results |
| POST | /submissions/{id}/ws-ticket | owner | Short-lived one-time ticket for WebSocket |
| WS | /ws/submissions/{id}?ticket=... | owner | Live per-test verdicts |

## AI explanations and review
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /submissions/{id}/explanations | owner (approved only), I, A | |
| GET | /review/explanations?status=PENDING | I (own problems), A | Review queue |
| PATCH | /review/explanations/{id} | I (own problems), A | Body: approve or reject |
| GET | /submissions/{id}/comments | owner, I, A | |
| POST | /submissions/{id}/comments | I (own problems), A | Body: line_number, body |

## Analytics and notifications
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /analytics/mastery | any (own) | Mastery per topic |
| GET | /analytics/progress | any (own) | Time series for the dashboard |
| GET | /notifications | any (own) | |
| PATCH | /notifications/{id}/read | any (own) | |

## System
| Method | Path | Who |
|---|---|---|
| GET | /health | public |

## Conventions
- Error body: `{"error": {"code": "FORBIDDEN", "message": "..."}}`.
- Status codes: 200, 201, 202 (queued), 400, 401 (not logged in), 403 (not allowed), 404, 422 (validation), 429 (rate limited).
- Return 404 instead of 403 when revealing that an object exists would leak information.
- Paging: `?page=1&page_size=20`.
- Verdict values: ACCEPTED, WRONG_ANSWER, TIME_LIMIT, MEMORY_LIMIT, RUNTIME_ERROR, COMPILE_ERROR.
- WebSocket message: `{"test_case_position": 2, "verdict": "ACCEPTED", "time_ms": 18}`, then a final `{"done": true, "final_verdict": "..."}`.
## Added in Phase 4
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /admin/worker/status | A | Worker heartbeat, queue depth, counts of queued, running, failed and stale submissions |

## Rate limiting
- `429` with a `Retry-After` header (seconds) when a user exceeds the limit. Error code `RATE_LIMITED`.
- `503` when the limiter or the ticket store cannot reach Redis.
- `POST /submissions/{id}/ws-ticket` response: `{"ticket": "...", "expires_in": 30}`. Single-use. Owner only; other users get 404.

## Live updates (WebSocket)
`WS /api/v1/ws/submissions/{id}?ticket=...` (owner only; ticket from `POST /submissions/{id}/ws-ticket`).
Messages (JSON): `{"type":"snapshot","status","final_verdict","attempts","cases":[{"position","is_hidden","verdict","time_ms"}]}`,
`{"type":"status","status":"RUNNING","attempts"}`, `{"type":"case","position","is_hidden","verdict","time_ms"}`,
`{"type":"done","status","final_verdict"}` (the server then closes), and `{"type":"ping"}`.
Close codes: 1008 invalid ticket, origin or submission; 1013 too many connections; 1011 server problem.

## Explanations
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /submissions/{id}/explanations | owner (APPROVED only), problem author and Admin (all) | Text only; hidden-test explanations are generic. Other users get 404 and an audit row. |

## Review (Instructor and Admin)
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /review/explanations?status=PENDING | I (own problems), A (all) | AI explanations only, paginated. No student identity. |
| GET | /review/explanations/{id} | I (own problem), A | Adds the student's code and the failed test. Others get 404 and an audit row. |
| PATCH | /review/explanations/{id} | I (own problem), A | Body `{"decision": "APPROVE" or "REJECT"}`. Template rows give 409. A repeated decision is a no-op. |

## Inline comments
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /submissions/{id}/comments | owner, problem author, Admin | Returns `{"can_comment": bool, "items": [...]}`. Items show the reviewer's role, never an email. Others get 404 and an audit row. |
| POST | /submissions/{id}/comments | problem author, Admin | Body `{"line_number", "body"}`. 400 if the line does not exist or there are already 100 comments. Students get 403. |
| DELETE | /comments/{id} | comment author, Admin | The submission's owner gets 403. Strangers get 404 (same message as for a missing comment). |

## Analytics
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /analytics/mastery | any (own data only) | `{"topics": [{"topic","attempts","failures","mastery_score","level","updated_at"}], "weakest_topic"}`, weakest first. `level` is `not_enough_data`, `weak`, `developing` or `strong`. |

| GET | /analytics/progress?days=30 | any (own data only) | `{"days","trend_window","summary","trend","daily","topics"}`. `days` is 7 to 365 and only sets the window of `daily`. The `trend` has at most 100 points, oldest first. Each topic has `first_rate`, `latest_rate`, `change` and `status` (`improving`, `declining`, `steady`, `not_enough_data`). |

## Notifications
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /notifications?unread_only=false&page=1&page_size=20 | any (own) | `{"items","total","unread","page","page_size"}`, newest first, page size 1 to 50 |
| GET | /notifications/unread-count | any (own) | `{"unread": n}` |
| PATCH | /notifications/{id}/read | owner | Idempotent. Another user's or a missing id gives the same 404 (the first is audited). |
| POST | /notifications/read-all | any (own) | `{"marked": n}` |

## Audit log (Admin), additions
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /admin/audit-logs | A | Each item now also has `user_email` (null when no user is known) |
| GET | /admin/audit-logs/actions | A | Sorted list of distinct action names (at most 200) |

## Exports and login limits (Day 33)
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | /analytics/report.csv | any (own data only) | `n, finished_at_utc, problem, topics, verdict`. Finished SUBMIT rows, oldest first, at most 5,000 (newest kept). Formula-safe. |
| GET | /admin/audit-logs/export.csv | A | `time_utc, user_email, action, outcome, target_type, target_id, ip_address`. Same filters as the list. Newest first, at most 10,000. Audited. |

`POST /auth/login` now returns `429` with `Retry-After` after too many attempts (default 10 per minute per email and 30 per minute per IP), and `503` if the limiter cannot reach Redis.
