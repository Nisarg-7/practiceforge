import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { getErrorMessage } from "../api/client";
import { createProblem } from "../api/problems";

export default function CreateProblemPage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [statement, setStatement] = useState("");
  const [difficulty, setDifficulty] = useState("EASY");
  const [timeLimit, setTimeLimit] = useState(2000);
  const [memoryLimit, setMemoryLimit] = useState(128);
  const [topicsText, setTopicsText] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const topics = topicsText
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      // No author or publish fields: the API sets the author from the token
      // and always creates a draft.
      const problem = await createProblem({
        title,
        statement_md: statement,
        difficulty,
        time_limit_ms: Number(timeLimit),
        memory_limit_mb: Number(memoryLimit),
        is_published: false,
        topics,
      });
      navigate(`/problems/${problem.id}`);
    } catch (err) {
      setError(getErrorMessage(err));
      setSubmitting(false);
    }
  }

  return (
    <section className="max-w-2xl">
      <Link to="/problems" className="text-sm text-blue-600 underline">
        ← All problems
      </Link>
      <h1 className="mb-4 mt-2 text-2xl font-bold">New problem</h1>

      <form onSubmit={handleSubmit} className="space-y-4 rounded bg-white p-4 shadow">
        {error && (
          <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-700">
            {error}
          </p>
        )}
        <label className="block text-sm">
          Title
          <input
            required
            minLength={3}
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="mt-1 w-full rounded border px-3 py-2"
          />
        </label>
        <label className="block text-sm">
          Statement (Markdown)
          <textarea
            required
            maxLength={20000}
            rows={10}
            value={statement}
            onChange={(e) => setStatement(e.target.value)}
            className="mt-1 w-full rounded border px-3 py-2 font-mono text-sm"
          />
        </label>
        <div className="grid gap-4 sm:grid-cols-3">
          <label className="block text-sm">
            Difficulty
            <select
              value={difficulty}
              onChange={(e) => setDifficulty(e.target.value)}
              className="mt-1 w-full rounded border px-3 py-2"
            >
              <option value="EASY">Easy</option>
              <option value="MEDIUM">Medium</option>
              <option value="HARD">Hard</option>
            </select>
          </label>
          <label className="block text-sm">
            Time limit (ms)
            <input
              type="number"
              min={100}
              max={10000}
              value={timeLimit}
              onChange={(e) => setTimeLimit(e.target.value)}
              className="mt-1 w-full rounded border px-3 py-2"
            />
          </label>
          <label className="block text-sm">
            Memory limit (MB)
            <input
              type="number"
              min={64}
              max={512}
              value={memoryLimit}
              onChange={(e) => setMemoryLimit(e.target.value)}
              className="mt-1 w-full rounded border px-3 py-2"
            />
          </label>
        </div>
        <label className="block text-sm">
          Topics (comma separated, max 5)
          <input
            value={topicsText}
            onChange={(e) => setTopicsText(e.target.value)}
            placeholder="arrays, math"
            className="mt-1 w-full rounded border px-3 py-2"
          />
        </label>
        <button
          type="submit"
          disabled={submitting}
          className="rounded bg-blue-600 px-4 py-2 text-white hover:bg-blue-700 disabled:opacity-50"
        >
          {submitting ? "Creating…" : "Create draft"}
        </button>
      </form>
    </section>
  );
}