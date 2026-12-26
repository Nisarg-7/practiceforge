import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import { decideReview, getReviewItem, listReviewItems } from "../api/review";
import { Badge } from "../components/ResultsPanel";

const PAGE_SIZE = 10;
const TABS = [
  ["PENDING", "Pending"],
  ["APPROVED", "Approved"],
  ["REJECTED", "Rejected"],
];

function Block({ title, text }) {
  return (
    <div>
      <p className="mb-1 text-xs font-medium text-gray-600">{title}</p>
      {/* Plain text: React escapes it, so code and output can never inject HTML. */}
      <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded bg-gray-100 p-2 text-xs">
        {text === "" || text == null ? "(empty)" : text}
      </pre>
    </div>
  );
}

function ReviewCard({ item, onChanged }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState(null); // { data, error }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return undefined;
    let cancelled = false;
    getReviewItem(item.id)
      .then((data) => {
        if (!cancelled) setDetail({ data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setDetail({ data: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [open, item.id]);

  async function decide(decision) {
    setError("");
    setBusy(true);
    try {
      await decideReview(item.id, decision);
      onChanged();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  const loadingDetail = open && !detail;

  return (
    <li className="space-y-3 rounded border bg-white p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Link to={`/problems/${item.problem_id}`} className="font-semibold text-blue-700 hover:underline">
            {item.problem_title}
          </Link>
          <span className="text-xs text-gray-600">
            Test #{item.test_position}
            {item.is_hidden ? " (hidden)" : ""}
          </span>
          <Badge verdict={item.verdict} />
        </div>
        <span className="text-xs text-gray-500">
          {item.model_name} · confidence {item.confidence ?? "n/a"} · {item.review_status.toLowerCase()}
        </span>
      </div>

      {/* The model's text, shown as plain text. */}
      <p className="whitespace-pre-wrap">{item.explanation}</p>
      <p className="whitespace-pre-wrap text-indigo-900">Hint: {item.hint}</p>

      {error && (
        <p role="alert" className="rounded bg-red-50 p-2 text-red-700">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <button
          onClick={() => decide("APPROVE")}
          disabled={busy || item.review_status === "APPROVED"}
          className="rounded bg-green-600 px-3 py-1 text-white hover:bg-green-700 disabled:opacity-40"
        >
          Approve
        </button>
        <button
          onClick={() => decide("REJECT")}
          disabled={busy || item.review_status === "REJECTED"}
          className="rounded bg-red-600 px-3 py-1 text-white hover:bg-red-700 disabled:opacity-40"
        >
          Reject
        </button>
        <button onClick={() => setOpen((value) => !value)} className="rounded border px-3 py-1 hover:bg-gray-100">
          {open ? "Hide details" : "Show code and failed test"}
        </button>
      </div>

      {loadingDetail && <p className="text-gray-500">Loading…</p>}
      {open && detail?.error && (
        <p role="alert" className="rounded bg-red-50 p-2 text-red-700">
          {detail.error}
        </p>
      )}
      {open && detail?.data && (
        <div className="space-y-3 border-t pt-3">
          <Block title="Student code (the author's name is not shown)" text={detail.data.code} />
          <div className="grid gap-3 sm:grid-cols-3">
            <Block title="Test input" text={detail.data.input_data} />
            <Block title="Expected output" text={detail.data.expected_output} />
            <Block title="Actual output" text={detail.data.actual_output} />
          </div>
          {detail.data.error_output && <Block title="Error" text={detail.data.error_output} />}
        </div>
      )}
    </li>
  );
}

export default function ReviewQueuePage() {
  const [status, setStatus] = useState("PENDING");
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState(null); // { key, data, error }

  const requestKey = `${status}|${page}|${reloadKey}`;

  useEffect(() => {
    let cancelled = false;
    listReviewItems({ status, page, page_size: PAGE_SIZE })
      .then((data) => {
        if (!cancelled) setResult({ key: requestKey, data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ key: requestKey, data: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [status, page, requestKey]);

  const loading = result?.key !== requestKey;
  const data = result?.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  function changeStatus(value) {
    setStatus(value);
    setPage(1);
  }

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">Review AI explanations</h1>
        <button
          onClick={() => setReloadKey((key) => key + 1)}
          className="rounded border px-3 py-1 text-sm hover:bg-gray-100"
        >
          Refresh
        </button>
      </div>
      <p className="text-sm text-gray-600">
        Students see an AI explanation only after you approve it. Until then they see the automatic template.
        You can change a decision later.
      </p>

      <div className="flex gap-2">
        {TABS.map(([value, label]) => (
          <button
            key={value}
            onClick={() => changeStatus(value)}
            className={`rounded px-3 py-1 text-sm ${
              status === value ? "bg-gray-900 text-white" : "border hover:bg-gray-100"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {loading && <p className="text-gray-500">Loading…</p>}
      {!loading && result.error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-red-700">
          {result.error}
        </p>
      )}
      {!loading && data && data.items.length === 0 && (
        <p className="text-gray-500">Nothing here.</p>
      )}
      {!loading && data && data.items.length > 0 && (
        <ul className="space-y-3">
          {data.items.map((item) => (
            <ReviewCard key={item.id} item={item} onChanged={() => setReloadKey((key) => key + 1)} />
          ))}
        </ul>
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