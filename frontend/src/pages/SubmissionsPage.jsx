import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import { listSubmissions } from "../api/submissions";
import { Badge } from "../components/ResultsPanel";

const PAGE_SIZE = 15;

export default function SubmissionsPage() {
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState(null); // { key, data, error }

  const requestKey = `${kind}|${page}`;

  useEffect(() => {
    let cancelled = false;
    const params = { mine: true, page, page_size: PAGE_SIZE };
    if (kind) params.kind = kind;
    listSubmissions(params)
      .then((data) => {
        if (!cancelled) setResult({ key: requestKey, data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ key: requestKey, data: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [kind, page, requestKey]);

  const loading = result?.key !== requestKey;
  const data = result?.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  function changeKind(value) {
    setKind(value);
    setPage(1);
  }

  return (
    <section>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">My submissions</h1>
        <label className="text-sm">
          Type{" "}
          <select value={kind} onChange={(e) => changeKind(e.target.value)} className="rounded border px-2 py-1">
            <option value="">All</option>
            <option value="SUBMIT">Submit</option>
            <option value="RUN">Run</option>
          </select>
        </label>
      </div>

      {result?.error && !loading && (
        <p role="alert" className="rounded bg-red-50 p-3 text-red-700">
          {result.error}
        </p>
      )}
      {loading && <p className="text-gray-500">Loading…</p>}
      {!loading && data && data.items.length === 0 && (
        <p className="text-gray-500">No submissions yet.</p>
      )}

      {!loading && data && data.items.length > 0 && (
        <div className="overflow-x-auto rounded border bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b bg-gray-50 text-xs uppercase text-gray-500">
              <tr>
                <th className="p-3">Problem</th>
                <th className="p-3">Type</th>
                <th className="p-3">Verdict</th>
                <th className="p-3">When</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((s) => (
                <tr key={s.id} className="border-b last:border-0">
                  <td className="p-3">
                    <Link to={`/submissions/${s.id}`} className="font-medium text-blue-700 hover:underline">
                      {s.problem_title}
                    </Link>
                  </td>
                  <td className="p-3">{s.kind}</td>
                  <td className="p-3">
                    {s.final_verdict ? <Badge verdict={s.final_verdict} /> : s.status}
                  </td>
                  <td className="p-3 text-gray-600">{new Date(s.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data && data.total > PAGE_SIZE && (
        <div className="mt-4 flex items-center justify-center gap-3 text-sm">
          <button
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
            className="rounded border px-3 py-1 hover:bg-gray-100 disabled:opacity-40"
          >
            Previous
          </button>
          <span>
            Page {page} of {totalPages}
          </span>
          <button
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            className="rounded border px-3 py-1 hover:bg-gray-100 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      )}
    </section>
  );
}