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
