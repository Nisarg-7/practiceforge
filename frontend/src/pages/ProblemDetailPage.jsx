import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import SolvePanel from "../components/SolvePanel";

import { getErrorMessage } from "../api/client";
import { addTestCase, getProblem, updateProblem } from "../api/problems";
import { useAuth } from "../auth/useAuth";

export default function ProblemDetailPage() {
  const { id } = useParams();
  const { user } = useAuth();
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState(null); // { key, problem, error }

  const requestKey = `${id}|${reloadKey}`;

  useEffect(() => {
    let cancelled = false;
    getProblem(id)
      .then((problem) => {
        if (!cancelled) setResult({ key: requestKey, problem, error: "" });
      })
      .catch((err) => {
        if (!cancelled) {
          const message =
            err.response?.status === 404 ? "Problem not found." : getErrorMessage(err);
          setResult({ key: requestKey, problem: null, error: message });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [id, requestKey]);

  if (result?.key !== requestKey) return <p className="text-gray-500">Loading…</p>;
  if (result.error) {
    return (
      <div>
        <p role="alert" className="mb-3 rounded bg-red-50 p-3 text-red-700">
          {result.error}
        </p>
        <Link to="/problems" className="text-blue-600 underline">
          Back to problems
        </Link>
      </div>
    );
  }

  const problem = result.problem;
  // Cosmetic only: the API enforces ownership on every change.
  const canManage = user.role === "ADMIN" || problem.author_id === user.id;
  const visibleTests = problem.test_cases.filter((c) => !c.is_hidden);

  return (
    <article className="space-y-6">
      <Link to="/problems" className="text-sm text-blue-600 underline">
        ← All problems
      </Link>

      <header>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold">{problem.title}</h1>
          <span className="rounded bg-gray-100 px-2 py-0.5 text-xs">{problem.difficulty}</span>
          {!problem.is_published && (
            <span className="rounded bg-orange-100 px-2 py-0.5 text-xs text-orange-700">draft</span>
          )}
        </div>
        <p className="mt-1 text-sm text-gray-600">
          {problem.topics.join(", ") || "no topics"} · {problem.time_limit_ms} ms ·{" "}
          {problem.memory_limit_mb} MB
        </p>
      </header>

      {/* react-markdown does not render raw HTML, so a statement cannot inject scripts. */}
      <section className="markdown rounded border bg-white p-4">
        <ReactMarkdown>{problem.statement_md}</ReactMarkdown>
      </section>

      <section>
        <h2 className="mb-2 text-lg font-semibold">Example tests</h2>
        {visibleTests.length === 0 ? (
          <p className="text-sm text-gray-500">No visible tests yet.</p>
        ) : (
          <div className="space-y-3">
            {visibleTests.map((testCase) => (
              <div key={testCase.id} className="grid gap-3 rounded border bg-white p-3 text-sm sm:grid-cols-2">
                <div>
                  <p className="mb-1 font-medium">Input #{testCase.position}</p>
                  <pre className="overflow-x-auto rounded bg-gray-100 p-2">{testCase.input_data}</pre>
                </div>
                <div>
                  <p className="mb-1 font-medium">Expected output</p>
                  <pre className="overflow-x-auto rounded bg-gray-100 p-2">{testCase.expected_output}</pre>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

            <SolvePanel key={problem.id} problemId={problem.id} />

      {canManage && (
        <ManagePanel
          problem={problem}
          onChanged={() => setReloadKey((key) => key + 1)}
        />
      )}
    </article>
  );
}

function ManagePanel({ problem, onChanged }) {
  const [inputData, setInputData] = useState("");
  const [expected, setExpected] = useState("");
  const [hidden, setHidden] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const hiddenCount = problem.test_cases.filter((c) => c.is_hidden).length;

  async function handleAddTest(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await addTestCase(problem.id, {
        input_data: inputData,
        expected_output: expected,
        is_hidden: hidden,
      });
      setInputData("");
      setExpected("");
      setHidden(false);
      onChanged();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function togglePublished() {
    setError("");
    setBusy(true);
    try {
      await updateProblem(problem.id, {
        title: problem.title,
        statement_md: problem.statement_md,
        difficulty: problem.difficulty,
        time_limit_ms: problem.time_limit_ms,
        memory_limit_mb: problem.memory_limit_mb,
        topics: problem.topics,
        is_published: !problem.is_published,
      });
      onChanged();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-4 rounded border border-blue-200 bg-blue-50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">Author panel</h2>
        <button
          onClick={togglePublished}
          disabled={busy}
          className="rounded bg-blue-600 px-3 py-1 text-sm text-white hover:bg-blue-700 disabled:opacity-50"
        >
          {problem.is_published ? "Unpublish" : "Publish"}
        </button>
      </div>
      <p className="text-sm text-gray-700">
        {problem.test_cases.length} test cases ({hiddenCount} hidden). Students never receive hidden
        tests. Publishing needs at least one visible test.
      </p>

      {error && (
        <p role="alert" className="rounded bg-red-100 p-2 text-sm text-red-700">
          {error}
        </p>
      )}

      <form onSubmit={handleAddTest} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm">
            Input
            <textarea
              value={inputData}
              onChange={(e) => setInputData(e.target.value)}
              maxLength={10000}
              rows={3}
              className="mt-1 w-full rounded border bg-white px-2 py-1 font-mono text-sm"
            />
          </label>
          <label className="block text-sm">
            Expected output
            <textarea
              required
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
              maxLength={10000}
              rows={3}
              className="mt-1 w-full rounded border bg-white px-2 py-1 font-mono text-sm"
            />
          </label>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={hidden} onChange={(e) => setHidden(e.target.checked)} />
          Hidden test (not shown to Students)
        </label>
        <button
          type="submit"
          disabled={busy}
          className="rounded border bg-white px-3 py-1 text-sm hover:bg-gray-100 disabled:opacity-50"
        >
          Add test case
        </button>
      </form>
    </section>
  );
}