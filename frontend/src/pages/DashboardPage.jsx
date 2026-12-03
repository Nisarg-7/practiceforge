import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import { listSubmissions } from "../api/submissions";
import { Badge } from "../components/ResultsPanel";

function Stat({ label, value }) {
  return (
    <div className="rounded border bg-white p-4">
      <p className="text-2xl font-bold">{value}</p>
      <p className="text-sm text-gray-600">{label}</p>
    </div>
  );
}

export default function DashboardPage() {
  const [result, setResult] = useState(null); // { data, error }

  useEffect(() => {
    let cancelled = false;
    listSubmissions({ mine: true, page_size: 100 })
      .then((data) => {
        if (!cancelled) setResult({ data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ data: null, error: getErrorMessage(err) });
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

  const items = result.data.items;
  const submits = items.filter((s) => s.kind === "SUBMIT");
  const accepted = submits.filter((s) => s.final_verdict === "ACCEPTED");
  const solved = new Set(accepted.map((s) => s.problem_id)).size;

  const byVerdict = {};
  for (const s of submits) {
    const key = s.final_verdict ?? s.status;
    byVerdict[key] = (byVerdict[key] ?? 0) + 1;
  }

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-bold">Dashboard</h1>

      <div className="grid gap-3 sm:grid-cols-3">
        <Stat label="Problems solved" value={solved} />
        <Stat label="Submissions" value={submits.length} />
        <Stat label="Runs" value={items.length - submits.length} />
      </div>
      <p className="text-xs text-gray-500">
        Based on your latest {items.length} attempts. Per-topic weakness analytics arrive in Phase 6.
      </p>

      <div>
        <h2 className="mb-2 text-lg font-semibold">Submission outcomes</h2>
        {Object.keys(byVerdict).length === 0 ? (
          <p className="text-sm text-gray-500">
            Nothing yet.{" "}
            <Link to="/problems" className="text-blue-600 underline">
              Solve your first problem
            </Link>
            .
          </p>
        ) : (
          <div className="flex flex-wrap gap-3">
            {Object.entries(byVerdict).map(([verdict, count]) => (
              <span key={verdict} className="flex items-center gap-2 text-sm">
                <Badge verdict={verdict} /> × {count}
              </span>
            ))}
          </div>
        )}
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-lg font-semibold">Recent attempts</h2>
          <Link to="/submissions" className="text-sm text-blue-600 underline">
            See all
          </Link>
        </div>
        <ul className="space-y-2">
          {items.slice(0, 5).map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 rounded border bg-white p-3 text-sm">
              <Link to={`/submissions/${s.id}`} className="font-medium text-blue-700 hover:underline">
                {s.problem_title}
              </Link>
              <span className="flex items-center gap-3">
                <span className="text-xs text-gray-500">{s.kind}</span>
                {s.final_verdict ? <Badge verdict={s.final_verdict} /> : <span>{s.status}</span>}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}