import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import { listProblems } from "../api/problems";
import { listSubmissions } from "../api/submissions";
import { Badge } from "../components/ResultsPanel";

export default function AuthorDashboardPage() {
  const [result, setResult] = useState(null); // { problems, submissions, error }

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      listProblems({ mine: true, page_size: 50 }),
      listSubmissions({ page_size: 15 }), // the API scopes this to your problems (Admin: all)
    ])
      .then(([problems, submissions]) => {
        if (!cancelled) setResult({ problems, submissions, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ problems: null, submissions: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!result) return <p className="text-gray-500">Loading…</p>;
  if (result.error) {
    return (
      <p role="alert" className="rounded bg-red-50 p-3 text-red-700">
        {result.error}
      </p>
    );
  }

  const { problems, submissions } = result;
  const drafts = problems.items.filter((p) => !p.is_published).length;

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">Author dashboard</h1>
        <Link to="/problems/new" className="rounded bg-blue-600 px-3 py-1 text-sm text-white hover:bg-blue-700">
          New problem
        </Link>
      </div>

      <div>
        <h2 className="mb-1 text-lg font-semibold">My problems</h2>
        <p className="mb-2 text-sm text-gray-600">
          {problems.total} total · {problems.total - drafts} published · {drafts} drafts
        </p>
        {problems.items.length === 0 ? (
          <p className="text-sm text-gray-500">You have not created any problems yet.</p>
        ) : (
          <ul className="space-y-2">
            {problems.items.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded border bg-white p-3 text-sm">
                <Link to={`/problems/${p.id}`} className="font-medium text-blue-700 hover:underline">
                  {p.title}
                </Link>
                <span className="flex items-center gap-2 text-xs text-gray-600">
                  <span>{p.difficulty}</span>
                  <span className={p.is_published ? "text-green-700" : "text-orange-600"}>
                    {p.is_published ? "published" : "draft"}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div>
        <h2 className="mb-2 text-lg font-semibold">Recent submissions on my problems</h2>
        {submissions.items.length === 0 ? (
          <p className="text-sm text-gray-500">No submissions yet.</p>
        ) : (
          <ul className="space-y-2">
            {submissions.items.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 rounded border bg-white p-3 text-sm">
                <Link to={`/submissions/${s.id}`} className="font-medium text-blue-700 hover:underline">
                  {s.problem_title}
                </Link>
                <span className="flex items-center gap-3">
                  <span className="text-xs text-gray-500">
                    {s.kind} · {new Date(s.created_at).toLocaleString()}
                  </span>
                  {s.final_verdict ? <Badge verdict={s.final_verdict} /> : <span>{s.status}</span>}
                </span>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-xs text-gray-500">
          The submitter's name appears here with the review screen in Phase 5.
        </p>
      </div>
    </section>
  );
}