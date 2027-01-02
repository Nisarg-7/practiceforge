import { useEffect, useState } from "react";

import { listAuditActions, listAuditLogs } from "../api/admin";
import { getErrorMessage } from "../api/client";
import { downloadAuditLog } from "../api/reports";

const PAGE_SIZE = 25;
const EMPTY = { action: "", outcome: "", from: "", to: "", userId: "" };

function buildFilterParams(filters) {
  const params = {};
  if (filters.action) params.action = filters.action;
  if (filters.outcome) params.outcome = filters.outcome;
  if (filters.userId.trim()) params.user_id = filters.userId.trim();
  if (filters.from) params.date_from = `${filters.from}T00:00:00Z`;
  if (filters.to) params.date_to = `${filters.to}T23:59:59Z`;
  return params;
}

export default function AdminAuditPage() {
  const [actions, setActions] = useState([]);
  const [draft, setDraft] = useState(EMPTY); // what the form shows
  const [filters, setFilters] = useState(EMPTY); // what was applied
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState(null); // { key, data, error }
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");

  const requestKey = JSON.stringify([filters, page, reloadKey]);

  useEffect(() => {
    listAuditActions()
      .then(setActions)
      .catch(() => {}); // the dropdown just stays empty if this fails
  }, []);

  useEffect(() => {
    let cancelled = false;
    listAuditLogs({ ...buildFilterParams(filters), page, page_size: PAGE_SIZE })
      .then((data) => {
        if (!cancelled) setResult({ key: requestKey, data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ key: requestKey, data: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [filters, page, requestKey]);

  const loading = result?.key !== requestKey;
  const data = result?.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  function applyFilters(event) {
    event.preventDefault();
    setFilters(draft);
    setPage(1);
  }

  function clearFilters() {
    setDraft(EMPTY);
    setFilters(EMPTY);
    setPage(1);
  }

  async function handleExport() {
    setExportError("");
    setExporting(true);
    try {
      await downloadAuditLog(buildFilterParams(filters)); // the filters that are currently applied
    } catch (err) {
      setExportError(getErrorMessage(err));
    } finally {
      setExporting(false);
    }
  }

  const field = "mt-1 w-full rounded border px-2 py-1";

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">Audit log</h1>
        <div className="flex gap-2">
          <button
            onClick={handleExport}
            disabled={exporting}
            className="rounded border px-3 py-1 text-sm hover:bg-gray-100 disabled:opacity-50"
          >
            {exporting ? "Preparing…" : "Export CSV"}
          </button>
          <button
            onClick={() => setReloadKey((key) => key + 1)}
            className="rounded border px-3 py-1 text-sm hover:bg-gray-100"
          >
            Refresh
          </button>
        </div>
      </div>
      <p className="text-sm text-gray-600">
        Who did what, including denied access. Use the Outcome filter on Denied to see security events. The
        export uses the filters you applied (newest first, at most 10,000 rows) and is itself logged.
      </p>
      {exportError && (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-700">
          {exportError}
        </p>
      )}

      <form onSubmit={applyFilters} className="grid gap-3 rounded border bg-white p-3 text-sm sm:grid-cols-5">
        <label>
          Action
          <select value={draft.action} onChange={(e) => setDraft({ ...draft, action: e.target.value })} className={field}>
            <option value="">All</option>
            {actions.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Outcome
          <select value={draft.outcome} onChange={(e) => setDraft({ ...draft, outcome: e.target.value })} className={field}>
            <option value="">All</option>
            <option value="ALLOWED">Allowed</option>
            <option value="DENIED">Denied</option>
          </select>
        </label>
        <label>
          From (UTC)
          <input type="date" value={draft.from} onChange={(e) => setDraft({ ...draft, from: e.target.value })} className={field} />
        </label>
        <label>
          To (UTC)
          <input type="date" value={draft.to} onChange={(e) => setDraft({ ...draft, to: e.target.value })} className={field} />
        </label>
        <label>
          User id
          <input
            value={draft.userId}
            onChange={(e) => setDraft({ ...draft, userId: e.target.value })}
            placeholder="optional"
            className={field}
          />
        </label>
        <div className="flex gap-2 sm:col-span-5">
          <button type="submit" className="rounded bg-blue-600 px-3 py-1 text-white hover:bg-blue-700">
            Apply
          </button>
          <button type="button" onClick={clearFilters} className="rounded border px-3 py-1 hover:bg-gray-100">
            Clear
          </button>
        </div>
      </form>

      {loading && <p className="text-gray-500">Loading…</p>}
      {!loading && result.error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-red-700">
          {result.error}
        </p>
      )}
      {!loading && data && data.items.length === 0 && <p className="text-gray-500">No matching entries.</p>}

      {!loading && data && data.items.length > 0 && (
        <>
          <p className="text-xs text-gray-500">{data.total} matching entries</p>
          <div className="overflow-x-auto rounded border bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b bg-gray-50 text-xs uppercase text-gray-500">
                <tr>
                  <th className="p-2">Time</th>
                  <th className="p-2">User</th>
                  <th className="p-2">Action</th>
                  <th className="p-2">Outcome</th>
                  <th className="p-2">Target</th>
                  <th className="p-2">IP</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr key={row.id} className="border-b last:border-0">
                    <td className="whitespace-nowrap p-2 text-gray-600">{new Date(row.created_at).toLocaleString()}</td>
                    <td className="p-2">{row.user_email ?? <span className="text-gray-500">unknown or anonymous</span>}</td>
                    <td className="p-2 font-mono text-xs">{row.action}</td>
                    <td className="p-2">
                      <span
                        className={`rounded px-2 py-0.5 text-xs ${
                          row.outcome === "DENIED" ? "bg-red-100 text-red-800" : "bg-green-100 text-green-800"
                        }`}
                      >
                        {row.outcome.toLowerCase()}
                      </span>
                    </td>
                    <td className="p-2 text-xs text-gray-600">
                      {row.target_type ? `${row.target_type} ${(row.target_id ?? "").slice(0, 8)}` : "–"}
                    </td>
                    <td className="p-2 text-xs text-gray-600">{row.ip_address ?? "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {data && data.total > PAGE_SIZE && (
        <div className="flex items-center justify-center gap-3 text-sm">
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