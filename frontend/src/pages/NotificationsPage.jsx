import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import { internalPath, listNotifications, markAllRead, markRead } from "../api/notifications";

const PAGE_SIZE = 15;

export default function NotificationsPage() {
  const navigate = useNavigate();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState(null); // { key, data, error }
  const [error, setError] = useState("");

  const requestKey = `${unreadOnly}|${page}|${reloadKey}`;

  useEffect(() => {
    let cancelled = false;
    listNotifications({ unread_only: unreadOnly, page, page_size: PAGE_SIZE })
      .then((data) => {
        if (!cancelled) setResult({ key: requestKey, data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ key: requestKey, data: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [unreadOnly, page, requestKey]);

  const loading = result?.key !== requestKey;
  const data = result?.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  async function openItem(item) {
    setError("");
    try {
      if (!item.read) await markRead(item.id);
    } catch (err) {
      setError(getErrorMessage(err));
      return;
    }
    const path = internalPath(item.link);
    if (path) navigate(path);
    else setReloadKey((key) => key + 1);
  }

  async function readAll() {
    setError("");
    try {
      await markAllRead();
      setReloadKey((key) => key + 1);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  }

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">Notifications</h1>
        <div className="flex items-center gap-3 text-sm">
          <label className="flex items-center gap-1">
            <input
              type="checkbox"
              checked={unreadOnly}
              onChange={(event) => {
                setUnreadOnly(event.target.checked);
                setPage(1);
              }}
            />
            Unread only
          </label>
          <button
            onClick={readAll}
            disabled={!data || data.unread === 0}
            className="rounded border px-3 py-1 hover:bg-gray-100 disabled:opacity-40"
          >
            Mark all read
          </button>
        </div>
      </div>

      {error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {loading && <p className="text-gray-500">Loading…</p>}
      {!loading && result.error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-red-700">
          {result.error}
        </p>
      )}
      {!loading && data && data.items.length === 0 && <p className="text-gray-500">Nothing here.</p>}

      {!loading && data && data.items.length > 0 && (
        <ul className="space-y-2">
          {data.items.map((item) => (
            <li key={item.id}>
              <button
                onClick={() => openItem(item)}
                className={`block w-full rounded border p-3 text-left text-sm hover:bg-gray-50 ${
                  item.read ? "bg-white" : "border-blue-200 bg-blue-50"
                }`}
              >
                {/* Plain text: React escapes it, so a message can never inject HTML. */}
                <span className={item.read ? "text-gray-700" : "font-medium"}>{item.message}</span>
                <span className="mt-1 block text-xs text-gray-500">{new Date(item.created_at).toLocaleString()}</span>
              </button>
            </li>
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