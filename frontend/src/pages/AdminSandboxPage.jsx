import { useEffect, useState } from "react";

import { getSandboxHealth, getWorkerStatus } from "../api/admin";
import { getErrorMessage } from "../api/client";

function Row({ label, value, good }) {
  const color = good === undefined ? "" : good ? "text-green-700" : "text-red-700";
  return (
    <div className="flex justify-between border-b py-2 text-sm last:border-0">
      <span className="text-gray-600">{label}</span>
      <span className={`font-medium ${color}`}>{String(value)}</span>
    </div>
  );
}

function Card({ title, state, children }) {
  return (
    <div className="space-y-2">
      <h2 className="text-lg font-semibold">{title}</h2>
      {state.error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-red-700">
          {state.error}
        </p>
      )}
      {state.data && <div className="rounded border bg-white px-4">{children(state.data)}</div>}
    </div>
  );
}

const fromSettled = (outcome) =>
  outcome.status === "fulfilled"
    ? { data: outcome.value, error: "" }
    : { data: null, error: getErrorMessage(outcome.reason) };

export default function AdminSandboxPage() {
  const [smoke, setSmoke] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState(null); // { key, sandbox, worker }

  const requestKey = `${smoke}|${reloadKey}`;

  useEffect(() => {
    let cancelled = false;
    Promise.allSettled([getSandboxHealth(smoke), getWorkerStatus()]).then(([sandbox, worker]) => {
      if (!cancelled) {
        setResult({ key: requestKey, sandbox: fromSettled(sandbox), worker: fromSettled(worker) });
      }
    });
    return () => {
      cancelled = true;
    };
  }, [smoke, requestKey]);

  const loading = result?.key !== requestKey;

  function refresh(withSmoke) {
    setSmoke(withSmoke);
    setReloadKey((key) => key + 1);
  }

  return (
    <section className="max-w-xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">System status</h1>
        <div className="flex gap-2">
          <button onClick={() => refresh(false)} className="rounded border px-3 py-1 text-sm hover:bg-gray-100">
            Refresh
          </button>
          <button
            onClick={() => refresh(true)}
            className="rounded bg-blue-600 px-3 py-1 text-sm text-white hover:bg-blue-700"
          >
            Run smoke test
          </button>
        </div>
      </div>

      {loading && <p className="text-gray-500">Checking…</p>}

      {!loading && (
        <>
          <Card title="Sandbox" state={result.sandbox}>
            {(data) => (
              <>
                <Row label="Overall" value={data.ok ? "OK" : "PROBLEM"} good={data.ok} />
                <Row label="Docker reachable" value={data.docker_available} good={data.docker_available} />
                <Row label="Docker version" value={data.docker_version ?? "unknown"} />
                <Row
                  label={`Image ${data.image}`}
                  value={data.image_present ? "present" : "missing"}
                  good={data.image_present}
                />
                <Row label="Sandbox containers right now" value={data.running_sandbox_containers} />
                <Row label="Max concurrent runs" value={data.max_concurrent} />
                <Row
                  label="Smoke test"
                  value={data.smoke_test ?? "not run"}
                  good={data.smoke_test === null ? undefined : data.smoke_test === "passed"}
                />
              </>
            )}
          </Card>

          <Card title="Grading worker and queue" state={result.worker}>
            {(data) => (
              <>
                <Row label="Redis reachable" value={data.redis_ok} good={data.redis_ok} />
                <Row
                  label="Worker alive"
                  value={
                    data.worker_alive
                      ? `yes (heartbeat ${data.seconds_since_heartbeat}s ago)`
                      : "no (start it with ./worker/start.sh)"
                  }
                  good={data.worker_alive}
                />
                <Row label="Jobs waiting in the queue" value={data.queue_depth ?? "unknown"} />
                <Row label="Submissions queued" value={data.submissions.queued} />
                <Row label="Submissions running" value={data.submissions.running} />
                <Row label="Failed (internal)" value={data.submissions.failed_internal} />
                <Row
                  label={`Stuck (no sign of life for ${data.stale_after_seconds}s)`}
                  value={data.submissions.stale_running}
                  good={data.submissions.stale_running === 0}
                />
              </>
            )}
          </Card>
        </>
      )}
      <p className="text-xs text-gray-500">
        Admin only. The API enforces this; hiding the link is only for convenience.
      </p>
    </section>
  );
}