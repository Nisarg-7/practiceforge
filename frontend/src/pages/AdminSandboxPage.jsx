import { useEffect, useState } from "react";

import { getSandboxHealth } from "../api/admin";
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

export default function AdminSandboxPage() {
  const [smoke, setSmoke] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState(null); // { key, data, error }

  const requestKey = `${smoke}|${reloadKey}`;

  useEffect(() => {
    let cancelled = false;
    getSandboxHealth(smoke)
      .then((data) => {
        if (!cancelled) setResult({ key: requestKey, data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setResult({ key: requestKey, data: null, error: getErrorMessage(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [smoke, requestKey]);

  const loading = result?.key !== requestKey;
  const data = result?.data;

  function refresh(withSmoke) {
    setSmoke(withSmoke);
    setReloadKey((key) => key + 1);
  }

  return (
    <section className="max-w-xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">Sandbox status</h1>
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
      {!loading && result?.error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-red-700">
          {result.error}
        </p>
      )}
      {!loading && data && (
        <div className="rounded border bg-white px-4">
          <Row label="Overall" value={data.ok ? "OK" : "PROBLEM"} good={data.ok} />
          <Row label="Docker reachable" value={data.docker_available} good={data.docker_available} />
          <Row label="Docker version" value={data.docker_version ?? "unknown"} />
          <Row label={`Image ${data.image}`} value={data.image_present ? "present" : "missing"} good={data.image_present} />
          <Row label="Sandbox containers right now" value={data.running_sandbox_containers} />
          <Row label="Max concurrent runs" value={data.max_concurrent} />
          <Row
            label="Smoke test"
            value={data.smoke_test ?? "not run"}
            good={data.smoke_test === null ? undefined : data.smoke_test === "passed"}
          />
        </div>
      )}
      <p className="text-xs text-gray-500">
        Admin only. The API enforces this; hiding the link is only for convenience.
      </p>
    </section>
  );
}