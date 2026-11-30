import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import { listProblems, listTopics } from "../api/problems";
import { useAuth } from "../auth/useAuth";

const PAGE_SIZE = 10;

const BADGE = {
  EASY: "bg-green-100 text-green-800",
  MEDIUM: "bg-yellow-100 text-yellow-800",
  HARD: "bg-red-100 text-red-800",
};

export default function ProblemsPage() {
  const { user } = useAuth();
  const [difficulty, setDifficulty] = useState("");
  const [topic, setTopic] = useState("");
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [topics, setTopics] = useState([]);
  const [result, setResult] = useState(null); // { key, data, error }

  const requestKey = `${difficulty}|${topic}|${page}|${reloadKey}`;

  useEffect(() => {
    listTopics()
      .then(setTopics)
      .catch(() => {}); // the filter just stays empty if this fails
  }, []);

  useEffect(() => {
    let cancelled = false;
    const params = { page, page_size: PAGE_SIZE };
    if (difficulty) params.difficulty = difficulty;
    if (topic) params.topic = topic;

    listProblems(params)
      .then((data) => {
        if (!cancelled) setResult({ key: requestKey, data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ key: requestKey, data: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [difficulty, topic, page, reloadKey, requestKey]);

  const loading = result?.key !== requestKey;
  const data = result?.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const canCreate = user.role === "INSTRUCTOR" || user.role === "ADMIN";

  function changeDifficulty(value) {
    setDifficulty(value);
    setPage(1);
  }

  function changeTopic(value) {
    setTopic(value);
    setPage(1);
  }

  return (
    <section>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">Problems</h1>
        <div className="flex gap-2">
          <button
            onClick={() => setReloadKey((key) => key + 1)}
            className="rounded border px-3 py-1 text-sm hover:bg-gray-100"
          >
            Reload
          </button>
          {canCreate && (
            <Link
              to="/problems/new"
              className="rounded bg-blue-600 px-3 py-1 text-sm text-white hover:bg-blue-700"
            >
              New problem
            </Link>
          )}
        </div>
      </div>

      <div className="mb-4 flex flex-wrap gap-3 text-sm">
        <label>
          Difficulty{" "}
          <select
            value={difficulty}
            onChange={(e) => changeDifficulty(e.target.value)}
            className="rounded border px-2 py-1"
          >
            <option value="">All</option>
            <option value="EASY">Easy</option>
            <option value="MEDIUM">Medium</option>
            <option value="HARD">Hard</option>
          </select>
        </label>
        <label>
          Topic{" "}
          <select
            value={topic}
            onChange={(e) => changeTopic(e.target.value)}
            className="rounded border px-2 py-1"
          >
            <option value="">All</option>
            {topics.map((t) => (
              <option key={t.id} value={t.name}>
                {t.name}
              </option>
            ))}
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
        <p className="text-gray-500">No problems match these filters.</p>
      )}

      {!loading && (
        <ul className="space-y-3">
          {data?.items.map((problem) => (
            <li key={problem.id} className="rounded border bg-white p-4">
              <div className="flex items-center justify-between gap-2">
                <Link to={`/problems/${problem.id}`} className="font-semibold text-blue-700 hover:underline">
                  {problem.title}
                </Link>
                <span className={`rounded px-2 py-0.5 text-xs ${BADGE[problem.difficulty] ?? ""}`}>
                  {problem.difficulty}
                </span>
              </div>
              <div className="mt-2 flex flex-wrap gap-2 text-xs text-gray-600">
                {problem.topics.map((name) => (
                  <span key={name} className="rounded bg-gray-100 px-2 py-0.5">
                    {name}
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