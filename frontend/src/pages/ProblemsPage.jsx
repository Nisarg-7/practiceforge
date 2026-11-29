import { useEffect, useState } from "react";

import { getErrorMessage } from "../api/client";
import { listProblems } from "../api/problems";

const BADGE = {
  EASY: "bg-green-100 text-green-800",
  MEDIUM: "bg-yellow-100 text-yellow-800",
  HARD: "bg-red-100 text-red-800",
};

export default function ProblemsPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    listProblems({ page_size: 50 })
      .then((result) => {
        if (!cancelled) setData(result);
      })
      .catch((err) => {
        if (!cancelled) setError(getErrorMessage(err));
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  function reload() {
    setData(null);
    setError("");
    setReloadKey((key) => key + 1);
  }

  return (
    <section>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-bold">Problems</h1>
        <button onClick={reload} className="rounded border px-3 py-1 text-sm hover:bg-gray-100">
          Reload
        </button>
      </div>

      {error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-red-700">
          {error}
        </p>
      )}
      {!data && !error && <p className="text-gray-500">Loading…</p>}
      {data && data.items.length === 0 && (
        <p className="text-gray-500">No problems yet. An Instructor can create some.</p>
      )}

      <ul className="space-y-3">
        {data?.items.map((problem) => (
          <li key={problem.id} className="rounded border bg-white p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-semibold">{problem.title}</h2>
              <span className={`rounded px-2 py-0.5 text-xs ${BADGE[problem.difficulty] ?? ""}`}>
                {problem.difficulty}
              </span>
            </div>
            <div className="mt-2 flex flex-wrap gap-2 text-xs text-gray-600">
              {problem.topics.map((topic) => (
                <span key={topic} className="rounded bg-gray-100 px-2 py-0.5">
                  {topic}
                </span>
              ))}
              <span>
                {problem.time_limit_ms} ms · {problem.memory_limit_mb} MB
              </span>
              {!problem.is_published && <span className="text-orange-600">draft</span>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}