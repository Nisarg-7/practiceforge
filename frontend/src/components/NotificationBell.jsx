import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import {
  getUnreadCount,
  internalPath,
  listNotifications,
  markAllRead,
  markRead,
} from "../api/notifications";

const POLL_MS = 30000;

export default function NotificationBell() {
  const navigate = useNavigate();
  const box = useRef(null);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState(null); // null = not loaded yet
  const [error, setError] = useState("");

  // Check the unread count every 30 seconds while the tab is visible (and when it becomes visible).
  useEffect(() => {
    let cancelled = false;
    async function poll() {
      if (document.visibilityState === "hidden") return;
      try {
        const count = await getUnreadCount();
        if (!cancelled) setUnread(count);
      } catch {
        // the bell is a convenience; a failed check is ignored
      }
    }
    poll();
    const timer = setInterval(poll, POLL_MS);
    document.addEventListener("visibilitychange", poll);
    return () => {
      cancelled = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", poll);
    };
  }, []);

  // Load the latest notifications whenever the dropdown opens.
  useEffect(() => {
    if (!open) return undefined;
    let cancelled = false;
    listNotifications({ page_size: 8 })
      .then((data) => {
        if (!cancelled) {
          setItems(data.items);
          setUnread(data.unread);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(getErrorMessage(err));
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  // Close on an outside click or Escape.
  useEffect(() => {
    if (!open) return undefined;
    function onMouseDown(event) {
      if (box.current && !box.current.contains(event.target)) setOpen(false);
    }
    function onKeyDown(event) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  async function openItem(item) {
    setOpen(false);
    if (!item.read) {
      try {
        await markRead(item.id);
        setUnread((count) => Math.max(0, count - 1));
      } catch {
        // still navigate; the item stays unread
      }
    }
    const path = internalPath(item.link);
    if (path) navigate(path);
  }

  async function readAll() {
    try {
      await markAllRead();
      setUnread(0);
      setItems((previous) => previous?.map((item) => ({ ...item, read: true })) ?? previous);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  }

  return (
    <div className="relative" ref={box}>
      <button
        onClick={() => setOpen((value) => !value)}
        aria-label={`Notifications, ${unread} unread`}
        aria-expanded={open}
        className="relative rounded border px-2 py-1 hover:bg-gray-100"
      >
        <span aria-hidden="true">🔔</span>
        {unread > 0 && (
          <span className="absolute -right-2 -top-2 min-w-5 rounded-full bg-red-600 px-1 text-center text-xs text-white">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-20 mt-2 w-80 rounded border bg-white shadow-lg">
          <div className="flex items-center justify-between border-b px-3 py-2 text-sm">
            <span className="font-semibold">Notifications</span>
            <button onClick={readAll} disabled={unread === 0} className="text-blue-600 hover:underline disabled:opacity-40">
              Mark all read
            </button>
          </div>
          {error && (
            <p role="alert" className="p-3 text-sm text-red-700">
              {error}
            </p>
          )}
          {!error && items === null && <p className="p-3 text-sm text-gray-500">Loading…</p>}
          {!error && items?.length === 0 && <p className="p-3 text-sm text-gray-500">Nothing yet.</p>}
          <ul className="max-h-80 overflow-y-auto">
            {items?.map((item) => (
              <li key={item.id} className="border-b last:border-0">
                <button onClick={() => openItem(item)} className="block w-full px-3 py-2 text-left text-sm hover:bg-gray-50">
                  {/* Plain text: React escapes it, so a message can never inject HTML. */}
                  <span className={item.read ? "text-gray-600" : "font-medium"}>
                    {!item.read && <span className="mr-1 text-blue-600">●</span>}
                    {item.message}
                  </span>
                  <span className="mt-0.5 block text-xs text-gray-500">{new Date(item.created_at).toLocaleString()}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="border-t px-3 py-2 text-center text-sm">
            <Link to="/notifications" onClick={() => setOpen(false)} className="text-blue-600 hover:underline">
              See all
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}