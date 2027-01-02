import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getMastery, getProgress } from "../api/analytics";
import { getErrorMessage } from "../api/client";
import { downloadProgressReport } from "../api/reports";
import { listSubmissions } from "../api/submissions";
import MasteryBars from "../components/MasteryBars";
import { Badge } from "../components/ResultsPanel";
import TrendChart from "../components/TrendChart";

const percent = (value) => (value === null || value === undefined ? "–" : `${Math.round(value * 100)}%`);

const STATUS_STYLE = {
  improving: "text-green-700",
  declining: "text-red-700",
  steady: "text-gray-700",
  not_enough_data: "text-gray-500",
};

const STATUS_LABEL = {
  improving: "improving",
  declining: "declining",
  steady: "steady",
  not_enough_data: "needs 6+ attempts",
};

const settled = (outcome) =>
  outcome.status === "fulfilled"
    ? { data: outcome.value, error: "" }
    : { data: null, error: getErrorMessage(outcome.reason) };

function Stat({ label, value }) {
  return (
    <div className="rounded border bg-white p-4">
      <p className="text-2xl font-bold">{value}</p>
      <p className="text-sm text-gray-600">{label}</p>
    </div>
  );
}

function Section({ title, state, children }) {
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold">{title}</h2>
      {state.error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-700">
          {state.error}
        </p>
      )}
      {state.data && <div className="rounded border bg-white p-4">{children(state.data)}</div>}
    </section>
  );
}

function DailyBars({ daily }) {
  if (daily.length === 0) return <p className="text-sm text-gray-500">No submissions in this period.</p>;
  const most = Math.max(...daily.map((d) => d.submits));
  return (
    <ul className="space-y-1 text-xs">
      {daily.map((d) => (
        <li key={d.day} className="flex items-center gap-2">
          <span className="w-24 shrink-0 text-gray-600">{d.day}</span>
          <span className="flex h-4 flex-1 overflow-hidden rounded bg-gray-100">
            <span className="bg-green-500" style={{ width: `${(d.accepted / most) * 100}%` }} />
            <span className="bg-red-400" style={{ width: `${((d.submits - d.accepted) / most) * 100}%` }} />
          </span>
          <span className="w-28 shrink-0 text-right text-gray-600">
            {d.accepted} / {d.submits} accepted
          </span>
        </li>
      ))}
    </ul>
  );
}

export default function DashboardPage() {
  const [days, setDays] = useState(30);
  const [result, setResult] = useState(null); // { key, progress, mastery, recent }
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");

  const requestKey = String(days);

  useEffect(() => {
    let cancelled = false;
    Promise.allSettled([
      getProgress(days),
      getMastery(),
      listSubmissions({ mine: true, page_size: 5 }),
    ]).then(([progress, mastery, recent]) => {
      if (!cancelled) {
        setResult({
          key: requestKey,
          progress: settled(progress),
          mastery: settled(mastery),
          recent: settled(recent),
        });
      }
    });
    return () => {
      cancelled = true;
    };
  }, [days, requestKey]);

  async function handleDownload() {
    setDownloadError("");
    setDownloading(true);
    try {
      await downloadProgressReport();
    } catch (err) {
      setDownloadError(getErrorMessage(err));
    } finally {
      setDownloading(false);
    }
  }

  if (result?.key !== requestKey) return <p className="text-gray-500">Loading…</p>;

  const summary = result.progress.data?.summary;
  const weakest = result.mastery.data?.weakest_topic;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">Dashboard</h1>
        <button
          onClick={handleDownload}
          disabled={downloading}
          className="rounded border bg-white px-3 py-1 text-sm hover:bg-gray-100 disabled:opacity-50"
        >
          {downloading ? "Preparing…" : "Download report (CSV)"}
        </button>
      </div>
      {downloadError && (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-700">
          {downloadError}
        </p>
      )}

      {summary && (
        <div className="grid gap-3 sm:grid-cols-4">
          <Stat label="Problems solved" value={`${summary.problems_solved} / ${summary.problems_attempted}`} />
          <Stat label="Graded submissions" value={summary.submits} />
          <Stat label="Acceptance rate" value={percent(summary.acceptance_rate)} />
          <Stat label="Weakest topic" value={weakest ?? "not enough data yet"} />
        </div>
      )}

      <Section title="Strengths and weaknesses" state={result.mastery}>
        {(data) => (
          <>
            <MasteryBars topics={data.topics} />
            <p className="mt-3 text-xs text-gray-500">
              The score starts at 50. Each graded Submit moves it 30% of the way towards 100 (accepted) or 0
              (anything else), so recent results count most. Run attempts never count. A topic needs 3 attempts
              before it is called weak or strong.
            </p>
          </>
        )}
      </Section>

      <Section title="Improvement over time" state={result.progress}>
        {(data) => <TrendChart points={data.trend} windowSize={data.trend_window} />}
      </Section>

      <Section title="Topic progress: first results vs latest results" state={result.progress}>
        {(data) =>
          data.topics.length === 0 ? (
            <p className="text-sm text-gray-500">No graded submissions yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b text-xs uppercase text-gray-500">
                  <tr>
                    <th className="py-2 pr-3">Topic</th>
                    <th className="py-2 pr-3">Attempts</th>
                    <th className="py-2 pr-3">First 3</th>
                    <th className="py-2 pr-3">Latest 3</th>
                    <th className="py-2">Trend</th>
                  </tr>
                </thead>
                <tbody>
                  {data.topics.map((t) => (
                    <tr key={t.topic} className="border-b last:border-0">
                      <td className="py-2 pr-3 font-medium">{t.topic}</td>
                      <td className="py-2 pr-3">{t.attempts}</td>
                      <td className="py-2 pr-3">{percent(t.first_rate)}</td>
                      <td className="py-2 pr-3">{percent(t.latest_rate)}</td>
                      <td className={`py-2 ${STATUS_STYLE[t.status]}`}>{STATUS_LABEL[t.status]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </Section>

      <section className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">Daily activity (UTC days)</h2>
          <label className="text-sm">
            Period{" "}
            <select
              value={days}
              onChange={(event) => setDays(Number(event.target.value))}
              className="rounded border px-2 py-1"
            >
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
            </select>
          </label>
        </div>
        {result.progress.error && (
          <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-700">
            {result.progress.error}
          </p>
        )}
        {result.progress.data && (
          <div className="rounded border bg-white p-4">
            <DailyBars daily={result.progress.data.daily} />
          </div>
        )}
      </section>

      <Section title="Recent attempts" state={result.recent}>
        {(data) =>
          data.items.length === 0 ? (
            <p className="text-sm text-gray-500">
              Nothing yet.{" "}
              <Link to="/problems" className="text-blue-600 underline">
                Solve your first problem
              </Link>
              .
            </p>
          ) : (
            <ul className="space-y-2">
              {data.items.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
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
          )
        }
      </Section>
    </div>
  );
}