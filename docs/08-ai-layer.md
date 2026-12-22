# AI layer (Phase 5)

The judge decides every verdict with plain code. The AI layer only EXPLAINS a failure. It can never change a verdict.

## Flow
1. The worker grades a submission and saves per-test results.
2. For the FIRST failing test (the final verdict is the first failure) one explanation is created and stored in `ai_explanations`.
3. Day 25 (now): the template fallback only. Day 26+: a model is tried first, and the template is the fallback.
4. The browser fetches `GET /submissions/{id}/explanations`.

## Rules
| Rule | Why |
|---|---|
| Explanations are separate rows, linked to a test result, never read by grading | AI cannot change a verdict |
| One explanation per failed submission (first failing test) | Bounded cost, and it matches how the final verdict is chosen |
| Hidden tests: generic text only, no input, expected, actual or error text (a compile error is the one exception) | Explanations must not leak hidden test data |
| Template explanations are stored APPROVED (deterministic and safe); AI explanations will start PENDING | Students see only APPROVED; the author and Admins see all |
| Output must pass `ExplanationDraft` (length limits, no extra fields, no control characters, confidence 0-1) | Model output is untrusted |
| A failure while explaining is logged and ignored | Help is optional; grading must never depend on it |
| A regrade deletes the old results and their explanations (ON DELETE CASCADE) | No stale help |
| `model_name`, `model_version`, `fallback_reason` are stored | Auditable: which model said what, and why the fallback ran |

## Template fallback
Deterministic text from facts: the first differing line, a case-only or spacing-only difference, empty output, line counts, the last traceback line and its line number, and a hint per error type.