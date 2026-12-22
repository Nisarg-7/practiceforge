import ExplanationList from "./ExplanationList";

const STYLE = {
  ACCEPTED: "bg-green-100 text-green-800",
  WRONG_ANSWER: "bg-red-100 text-red-800",
  TIME_LIMIT: "bg-orange-100 text-orange-800",
  MEMORY_LIMIT: "bg-orange-100 text-orange-800",
  RUNTIME_ERROR: "bg-red-100 text-red-800",
  COMPILE_ERROR: "bg-purple-100 text-purple-800",
};

const LABEL = {
  ACCEPTED: "Accepted",
  WRONG_ANSWER: "Wrong Answer",
  TIME_LIMIT: "Time Limit Exceeded",
  MEMORY_LIMIT: "Memory Limit Exceeded",
  RUNTIME_ERROR: "Runtime Error",
  COMPILE_ERROR: "Compile/Syntax Error",
};

export function Badge({ verdict }) {
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-medium ${STYLE[verdict] ?? "bg-gray-100"}`}>
      {LABEL[verdict] ?? verdict}
    </span>
  );
}

function Block({ title, text }) {
  return (
    <div>
      <p className="mb-1 font-medium">{title}</p>
      {/* Rendered as plain text: React escapes it, so program output can never inject HTML. */}
      <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded bg-gray-100 p-2">
        {text === "" ? "(empty)" : text}
      </pre>
    </div>
  );
}

export default function ResultsPanel({ result }) {
  const passed = result.results.filter((r) => r.verdict === "ACCEPTED").length;
  const failedAndDone =
    result.status === "DONE" && result.final_verdict && result.final_verdict !== "ACCEPTED";

  return (
    <section className="space-y-3 rounded border bg-white p-4" aria-live="polite">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="font-semibold">{result.kind === "RUN" ? "Run result" : "Submission result"}</h3>
        {result.final_verdict && <Badge verdict={result.final_verdict} />}
        <span className="text-sm text-gray-600">
          {passed} / {result.results.length} tests passed
        </span>
      </div>

      {(result.status === "QUEUED" || result.status === "RUNNING") && (
        <p className="rounded bg-blue-50 p-3 text-sm text-blue-800">
          {result.status === "QUEUED"
            ? "Queued: waiting for the grading worker (is it running?)…"
            : "Grading… results appear test by test."}
        </p>
      )}

      {result.status === "FAILED_INTERNAL" && (
        <p role="alert" className="rounded bg-yellow-50 p-3 text-sm text-yellow-800">
          The judge had an internal problem. This is not a verdict on your code. Please try again.
        </p>
      )}

      <ul className="space-y-2">
        {result.results.map((r) => {
          // Live entries carry no input (undefined). Finished entries carry a string,
          // or null when the test is hidden from this viewer.
          const hasDetails = r.input_data !== null && r.input_data !== undefined;
          const masked = r.input_data === null;
          return (
            <li key={r.position} className="rounded border p-2 text-sm">
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-medium">
                  Test #{r.position}
                  {r.is_hidden ? " (hidden)" : ""}
                </span>
                <Badge verdict={r.verdict} />
                {r.time_ms !== null && r.time_ms !== undefined && (
                  <span className="text-xs text-gray-500">
                    {r.time_ms} ms{r.memory_kb ? ` · ${r.memory_kb} KB` : ""}
                  </span>
                )}
              </div>
              {hasDetails && r.verdict !== "ACCEPTED" && (
                <div className="mt-2 grid gap-3 sm:grid-cols-3">
                  <Block title="Input" text={r.input_data} />
                  <Block title="Expected" text={r.expected_output ?? ""} />
                  <Block title="Your output" text={r.actual_output ?? ""} />
                </div>
              )}
              {r.error_output && hasDetails && (
                <div className="mt-2">
                  <Block title="Error" text={r.error_output} />
                </div>
              )}
              {masked && (
                <p className="mt-1 text-xs text-gray-500">Details of hidden tests are not shown.</p>
              )}
            </li>
          );
        })}
      </ul>

      {failedAndDone && result.id && <ExplanationList submissionId={result.id} />}

      <p className="text-xs text-gray-500">
        Time is measured around your code (container start-up excluded). Memory is the peak used.
      </p>
    </section>
  );
}