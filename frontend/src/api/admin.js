import { api } from "./client";

export async function getSandboxHealth(smoke = false) {
  const { data } = await api.get("/admin/sandbox/health", {
    params: { smoke },
    timeout: 30000, // the smoke test starts a real container
  });
  return data;
}

export async function getWorkerStatus() {
  const { data } = await api.get("/admin/worker/status");
  return data;
}

export async function listAuditLogs(params = {}) {
  const { data } = await api.get("/admin/audit-logs", { params });
  return data;
}

export async function listAuditActions() {
  const { data } = await api.get("/admin/audit-logs/actions");
  return data;
}