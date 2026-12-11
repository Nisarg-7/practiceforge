# Grading lifecycle

`app/services/submission_runner.py::process_submission` is the only code that grades a stored submission.

| State | Meaning | Next |
|---|---|---|
| QUEUED | Stored, not started | RUNNING |
| RUNNING | A worker is grading (attempts += 1) | DONE, FAILED_INTERNAL, or RUNNING again after a crash |
| DONE | Final verdict saved | none |
| FAILED_INTERNAL | Our infrastructure failed; no verdict | none |

Rules:
- **Idempotent:** DONE and FAILED_INTERNAL submissions are never processed again. Restarting a RUNNING one deletes its partial results first.
- **Bounded retries:** after 3 attempts the submission becomes FAILED_INTERNAL.
- **Total budget (`SUBMISSION_TOTAL_TIMEOUT_SECONDS`, default 60):** the final verdict is the first failing test, so after one failure the remaining tests cannot change it and are skipped. If every test so far passed, no fair verdict exists, so the result is FAILED_INTERNAL.
- **Never judge an empty test list.**
- **Results are saved after every test** (basis for live updates in Phase 4).
- **Verdicts come only from `grading.py`.** No AI.