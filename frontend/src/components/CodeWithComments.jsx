import { useEffect, useState } from "react";

import { getErrorMessage } from "../api/client";
import { addComment, deleteComment, listComments } from "../api/comments";

export default function CodeWithComments({ submissionId, code }) {
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState(null); // { data, error }; the last data stays visible while reloading
  const [openLine, setOpenLine] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    listComments(submissionId)
      .then((data) => {
        if (!cancelled) setResult({ data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ data: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [submissionId, reloadKey]);

  const data = result?.data ?? null;
  const canComment = Boolean(data?.can_comment); // the server decides; the API enforces it again
  const lines = code.split("\n");
  const byLine = {};
  for (const item of data?.items ?? []) {
    (byLine[item.line_number] ??= []).push(item);
  }

  async function handleAdd(event, lineNumber) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await addComment(submissionId, lineNumber, text);
      setText("");
      setOpenLine(null);
      setReloadKey((key) => key + 1);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(commentId) {
    setError("");
    try {
      await deleteComment(commentId);
      setReloadKey((key) => key + 1);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  }

  return (
    <div className="space-y-2">
      {canComment && (
        <p className="text-xs text-gray-600">Click a line number to add a comment on that line.</p>
      )}
      {result?.error && (
        <p role="alert" className="rounded bg-yellow-50 p-2 text-xs text-yellow-800">
          Comments could not be loaded: {result.error}
        </p>
      )}
      {error && (
        <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-700">
          {error}
        </p>
      )}

      <div className="overflow-x-auto rounded border bg-gray-900 text-sm text-gray-100">
        {lines.map((line, index) => {
          const number = index + 1;
          const comments = byLine[number] ?? [];
          return (
            <div key={number}>
              <div className="flex">
                <button
                  type="button"
                  disabled={!canComment}
                  onClick={() => {
                    setOpenLine(openLine === number ? null : number);
                    setText("");
                    setError("");
                  }}
                  className={`w-12 shrink-0 select-none px-2 text-right font-mono text-xs ${
                    canComment ? "text-blue-300 hover:bg-gray-800" : "text-gray-500"
                  }`}
                  title={canComment ? "Add a comment" : undefined}
                >
                  {number}
                </button>
                {/* Plain text: React escapes it, so submitted code can never run in the page. */}
                <pre className="flex-1 whitespace-pre-wrap break-words px-2 font-mono">{line === "" ? " " : line}</pre>
              </div>

              {comments.map((comment) => (
                <div key={comment.id} className="ml-12 border-l-4 border-amber-400 bg-amber-50 px-3 py-2 text-gray-900">
                  <div className="flex items-center justify-between gap-2 text-xs text-gray-600">
                    <span>
                      {comment.author_role.toLowerCase()} · {new Date(comment.created_at).toLocaleString()}
                    </span>
                    {comment.can_delete && (
                      <button onClick={() => handleDelete(comment.id)} className="text-red-700 hover:underline">
                        Delete
                      </button>
                    )}
                  </div>
                  <p className="whitespace-pre-wrap text-sm">{comment.body}</p>
                </div>
              ))}

              {canComment && openLine === number && (
                <form
                  onSubmit={(event) => handleAdd(event, number)}
                  className="ml-12 space-y-2 bg-gray-100 px-3 py-2 text-gray-900"
                >
                  <textarea
                    required
                    maxLength={2000}
                    rows={3}
                    value={text}
                    onChange={(event) => setText(event.target.value)}
                    placeholder={`Comment on line ${number}`}
                    className="w-full rounded border bg-white px-2 py-1 text-sm"
                  />
                  <button
                    type="submit"
                    disabled={busy || text.trim() === ""}
                    className="rounded bg-blue-600 px-3 py-1 text-xs text-white hover:bg-blue-700 disabled:opacity-50"
                  >
                    {busy ? "Saving…" : "Add comment"}
                  </button>
                </form>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}