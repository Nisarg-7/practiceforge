# Analytics: weakness tracking

`topic_mastery` has one row per (student, topic): attempts, failures and a mastery score from 0 to 100.

## The rule
- Only graded **Submit** counts. Run is practice. `FAILED_INTERNAL` gave the student no verdict, so it never counts.
- Start at 50. Accepted moves the score 30% of the way to 100. Any other verdict moves it 30% of the way to 0 (an exponential moving average). Recent results matter most, and a fixed topic recovers.
- Every topic of the problem gets the same result.
- Levels (need at least 3 attempts): below 40 is weak, 70 and above is strong, otherwise developing.

| Rule | Why |
|---|---|
| The update runs in the same transaction that marks the submission DONE | A submission can never be counted twice, or counted without a verdict |
| It runs in a savepoint; a failure is logged and the verdict stays | Analytics must never change a grade |
| The row is locked (`SELECT ... FOR UPDATE`) and topics are processed in a fixed order | Two workers cannot lose an update or deadlock |
| `rebuild_mastery` recomputes everything from stored submissions with the same formula | The numbers can always be repaired; a test checks that live updates and a rebuild agree |
| CHECK constraints: attempts at least 0, failures between 0 and attempts, score 0 to 100 | The database protects the numbers even if the code has a bug |
| Index (user_id, mastery_score) | "My weakest topics" is an index-friendly query |
| `GET /analytics/mastery` filters by the logged-in user only | No way to ask for another student's data |

Limitation: the score is a heuristic. It says "recent results on this topic are going badly", not "you do not understand it". A topic with fewer than 3 attempts is never labelled.

## Progress dashboard (Day 31)

`GET /analytics/progress?days=30` is computed in SQL for the logged-in student only (`app/services/progress.py`). The same fairness rules apply: only finished SUBMIT rows with a verdict count.

| Part | SQL technique | Meaning |
|---|---|---|
| summary | aggregates with `FILTER` and `COUNT(DISTINCT ...)` | submits, accepted, problems attempted and solved |
| trend | `row_number()` and `avg(...) OVER (ORDER BY finished_at ROWS BETWEEN 9 PRECEDING AND CURRENT ROW)` | acceptance rate of each submit and the 9 before it. The window runs over the whole history, then the latest 100 points are returned |
| daily | `GROUP BY` UTC day, window set by `days` (7 to 365) | submits and accepted per day |
| topics | two `row_number()` partitions per topic (oldest first, newest first) plus `FILTER` | acceptance rate of the first 3 results versus the latest 3 |

Topic status needs at least 6 attempts, so the two samples never overlap. A change of 20 percentage points or more is "improving" or "declining", otherwise "steady".

| Rule | Why |
|---|---|
| Plain SQL with bound parameters; only our own integer constants are placed in the text | No SQL injection route |
| The user id comes from the token, never from a parameter | Nobody can read another student's progress |
| Index (`user_id`, `kind`, `status`, `finished_at`) | One student's finished Submit rows in time order. On a small table PostgreSQL may still prefer a sequential scan, which is correct. The index matters as the table grows. |

Limitations: the numbers describe recent results, not understanding. A rate based on 3 results is noisy, which is why small samples are labelled "not enough data".
