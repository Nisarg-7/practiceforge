import { useEffect, useRef, useState } from "react";

import { getErrorMessage } from "../api/client";
import { watchSubmission } from "../api/live";
import { getSubmission, runCode, submitCode } from "../api/submissions";
import CodeEditor from "./CodeEditor";
import ResultsPanel from "./ResultsPanel";

const MAX_CODE = 50000; // same limit as the API and the database
const STARTER = "# Read input with input(), print the answer with print()\n";
const POLL_MS = 1000;
const POLL_MAX_MS = 150000;
const FINISHED = new Set(["DONE", "FAILED_INTERNAL"]);

const draftKey = (problemId) => `pf_draft_${problemId}`;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function loadDraft(problemId) {
  try {
    return localStorage.getItem(draftKey(problemId)) ?? STARTER;
  } catch {
    return STARTER; // storage can be blocked; the editor still works
  }
}

function saveDraft(problemId, code) {
  try {
    localStorage.setItem(draftKey(problemId), code);
  } catch {
    // ignore: the draft just isn't remembered
  }
}

// A live entry has status only: no input or output (those come later over the REST API).
const liveCase = (c) => ({
  position: c.position,
  is_hidden: c.is_hidden,
  verdict: c.verdict,
  time_ms: c.time_ms ?? null,
  memory_kb: null,
});

function applyEvent(previous, event) {
  if (!previous) return previous;
  switch (event.type) {
    case "snapshot":
      return {
        ...previous,
        status: event.status,
        attempts: event.attempts,
        final_verdict: event.final_verdict,
        results: event.cases.map(liveCase),
      };
    case "status": // a (re)started attempt: earlier partial results no longer count
      return { ...previous, status: event.status, results: [] };
    case "case": {
      const others = previous.results.filter((r) => r.position !== event.position);
      const results = [...others, liveCase(event)].sort((a, b) => a.position - b.position);
      return { ...previous, status: "RUNNING", results };
    }
    case "done":
      return { ...previous, status: event.status, final_verdict: event.final_verdict };
    default:
      return previous;
  }
}

export default function SolvePanel({ problemId }) {
  const [code, setCode] = useState(() => loadDraft(problemId));
  const [busy, setBusy] = useState(""); // "", "run" or "submit"
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const alive = useRef(true);
  const controller = useRef(null);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false; // stop polling and close the live connection when the page is left
      controller.current?.abort();
    };
  }, []);

  const tooLong = code.length > MAX_CODE;
  const blank = code.trim() === "";

  function handleChange(next) {
    setCode(next);
    saveDraft(problemId, next);
  }

  async function execute(kind) {
    setError("");
    setBusy(kind);
    controller.current = new AbortController();
    try {
      let data = kind === "run" ? await runCode(problemId, code) : await submitCode(problemId, code);
      if (alive.current) setResult(data);

      if (!FINISHED.has(data.status)) {
        // 1. Live: events arrive test by test. If this fails or ends early, step 2 takes over.
        try {
          await watchSubmission(
            data.id,
            (event) => {
              if (alive.current) setResult((previous) => applyEvent(previous, event));
            },
            controller.current.signal,
          );
        } catch {
          // no live connection (rate limit, Redis down...): polling below still works
        }

        // 2. The authoritative result over REST (hidden tests masked by the server),
        //    and polling as the fallback if the job is still not finished.
        const startedAt = Date.now();
        data = await getSubmission(data.id);
        if (alive.current) setResult(data);
        while (alive.current && !FINISHED.has(data.status)) {
          if (Date.now() - startedAt > POLL_MAX_MS) {
            setError("Still waiting for the judge. Check My submissions in a moment.");
            break;
          }
          await sleep(POLL_MS);
          data = await getSubmission(data.id);
          if (alive.current) setResult(data);
        }
      }
    } catch (err) {
      if (alive.current) {
        setResult(null);
        setError(getErrorMessage(err));
      }
    } finally {
      if (alive.current) setBusy("");
    }
  }

  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">Your solution (Python)</h2>
      <CodeEditor value={code} onChange={handleChange} />

      <div className="flex flex-wrap items-center gap-3">
        <button
          onClick={() => execute("run")}
          disabled={Boolean(busy) || blank || tooLong}
          className="rounded border bg-white px-4 py-2 text-sm hover:bg-gray-100 disabled:opacity-50"
        >
          {busy === "run" ? "Running…" : "Run (visible tests)"}
        </button>
        <button
          onClick={() => execute("submit")}
          disabled={Boolean(busy) || blank || tooLong}
          className="rounded bg-green-600 px-4 py-2 text-sm text-white hover:bg-green-700 disabled:opacity-50"
        >
          {busy === "submit" ? "Submitting…" : "Submit (all tests)"}
        </button>
        <span className={`text-xs ${tooLong ? "text-red-600" : "text-gray-500"}`}>
          {code.length} / {MAX_CODE} characters
        </span>
      </div>

      {error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {result && <ResultsPanel result={result} />}
    </section>
  );
}