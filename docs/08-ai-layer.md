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
## The AI path (Day 26)

    failed submission -> template row (always, APPROVED)
                      -> AI attempt -> valid + confident? -> AI row (PENDING, Instructor reviews)
                                    -> otherwise: only the template, with fallback_reason

| Rule | Why |
|---|---|
| `AiProvider` interface; `FakeProvider` for tests; the real provider is chosen on Day 27 | Never depend on one hosted service |
| The template is always stored (APPROVED); the AI row is extra (PENDING) | Students get help at once; AI text needs review |
| A student sees the approved AI text instead of the template, never a PENDING or REJECTED one | Review is enforced in the SQL query |
| Hidden test data is never sent to a model; a hidden compile error sends code and error only | Prompts must not leak hidden tests |
| Student code is wrapped in tags, tags inside it are removed, and the system prompt calls it untrusted data | Prompt-injection hygiene. The real defence is validation plus review |
| Output must be one JSON object passing `ExplanationDraft`, with no code block | Untrusted output; hints, not full solutions |
| Hard timeout (`AI_TIMEOUT_SECONDS`, default 15) enforced outside the provider | A stuck provider cannot stall grading |
| Confidence below `AI_MIN_CONFIDENCE` (0.6) means template only | Low-confidence text is not shown |
| Own rate limit (`RATE_LIMIT_AI_PER_MINUTE`); a broken limiter means no AI call | Protects a free quota; fail closed |
| `fallback_reason` records why: ai_not_configured, hidden_test, rate_limited, rate_limit_unavailable, timeout, provider_error, malformed, policy, low_confidence, awaiting_review | Auditable |
| `FakeProvider` is ignored unless APP_ENV is development | A canned provider must not run elsewhere |

Known trade-off: explanations are created before the "done" event, so a slow model delays the final result by up to the timeout.

## Provider choice (Day 27, checked 24 Dec 2026)

| Option | Verdict |
|---|---|
| **Groq free tier (chosen)** | No card, very fast, OpenAI-compatible. Limits changed several times in 2026 and are only shown reliably in the console (Settings, Limits). |
| Google Gemini free tier | Usable, but free-tier prompts may be used by Google. Reachable through the same class if its compatibility endpoint is configured. |
| OpenRouter free models | Same class, different base URL. |
| Local Ollama | No data leaves the laptop, but only tiny models fit in a 4 GB WSL cap, with weak explanations. Same class with `http://localhost:11434/v1`. |

`OpenAiCompatibleProvider` talks to any host with `POST {base_url}/chat/completions`. Switching hosts means changing `AI_BASE_URL`, `AI_MODEL` and `AI_API_KEY` in `.env`, with no code change.

| Rule | Why |
|---|---|
| `AI_BASE_URL` must be https unless it is localhost | Code and the key must not travel in plain text |
| The key is a `SecretStr`, hidden from `repr`, and provider errors contain only `HTTP <status>` | No key or prompt in logs |
| Redirects are not followed | A redirect cannot carry the key elsewhere |
| Responses over 200 KB are rejected | Bounded memory |
| `AI_JSON_MODE=false` if a model rejects JSON mode | Our parser is the real gate |

Privacy: the model sees the student's code, the problem title, the visible test and the error. It never sees emails or names, and hidden test data never leaves the machine. Free tiers may log or train on prompts, so practice code must not contain secrets.

## Evaluation (`python -m app.scripts.ai_eval`)
8 synthetic failures (wrong answer x3, runtime error x3, syntax error, time limit). "Usable" means valid JSON, within limits, no code block, confidence at or above `AI_MIN_CONFIDENCE`. Correctness of the advice is judged by reading it.

| Date | Model | Usable | Avg latency | My notes on correctness |
|---|---|---|---|---|
| (fill in after your run) | | / 8 | s | |

## Review (Day 28)

| Rule | Why |
|---|---|
| AI rows start PENDING; only an Instructor (own problems) or Admin can approve or reject | Students must not see unreviewed model text |
| Approved AI text replaces the template for the student; rejected or pending keeps the template | One query rule in the explanations endpoint |
| A decision can be changed later | A wrongly approved text must be revocable |
| Template rows are not reviewable (409) | They are deterministic and approved automatically |
| The queue is scoped by `problem.author_id` inside the SQL query; strangers get 404 plus an audit row | Object-level authorization without loading other people's rows |
| Reviewers see the student's code and the failed test, but no name or email | Enough context to judge, no identity |
| Audit actions: `explanation.approve`, `explanation.reject` (once per real change), `explanation.review` and `explanation.review_read` when denied | Who decided what, and who tried to read what they should not |
| A review never changes a verdict | Verdicts are decided by the judge only |
