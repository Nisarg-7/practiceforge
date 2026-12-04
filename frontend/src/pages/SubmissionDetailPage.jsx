import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import { getSubmission } from "../api/submissions";
import ResultsPanel from "../components/ResultsPanel";

export default function SubmissionDetailPage() {
  const { id } = useParams();
  const [result, setResult] = useState(null); // { key, submission, error }

  useEffect(() => {
    let cancelled = false;
    getSubmission(id)
      .then((submission) => {
        if (!cancelled) setResult({ key: id, submission, error: "" });
      })
      .catch((err) => {
        if (!cancelled) {
          // The API answers 404 both for "missing" and "not yours", so the page says the same.
          const message = err.response?.status === 404 ? "Submission not found." : getErrorMessage(err);
          setResult({ key: id, submission: null, error: message });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  if (result?.key !== id) return <p className="text-gray-500">Loading…</p>;
  if (result.error) {
    return (
      <div>
        <p role="alert" className="mb-3 rounded bg-red-50 p-3 text-red-700">
          {result.error}
        </p>
        <Link to="/submissions" className="text-blue-600 underline">
          Back to submissions
        </Link>
      </div>
    );
  }

  const s = result.submission;
  return (
    <article className="space-y-5">
      <Link to="/submissions" className="text-sm text-blue-600 underline">
        ← My submissions
      </Link>
      <header>
        <h1 className="text-2xl font-bold">{s.problem_title}</h1>
        <p className="mt-1 text-sm text-gray-600">
          {s.kind} · {new Date(s.created_at).toLocaleString()} ·{" "}
          <Link to={`/problems/${s.problem_id}`} className="text-blue-600 underline">
            open problem
          </Link>
        </p>
      </header>

      <section>
        <h2 className="mb-2 text-lg font-semibold">Code</h2>
        {/* Plain text in <pre>: React escapes it, so submitted code can never run in the page. */}
        <pre className="overflow-x-auto rounded border bg-gray-900 p-3 text-sm text-gray-100">{s.code}</pre>
      </section>

      <ResultsPanel result={s} />
    </article>
  );
}