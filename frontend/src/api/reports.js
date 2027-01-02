import { api } from "./client";

// Download a CSV through the normal API client, so the login token is sent in a header
// (never in the URL). The file is saved under a fixed name chosen here.
async function downloadCsv(path, params, filename) {
  try {
    const response = await api.get(path, { params, responseType: "blob", timeout: 60000 });
    const url = URL.createObjectURL(response.data);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    // An error body arrives as a Blob too; turn it back into JSON so the message can be shown.
    const body = error?.response?.data;
    if (body instanceof Blob) {
      try {
        error.response.data = JSON.parse(await body.text());
      } catch {
        // keep the original error
      }
    }
    throw error;
  }
}

export function downloadProgressReport() {
  return downloadCsv("/analytics/report.csv", {}, "practiceforge-progress.csv");
}

export function downloadAuditLog(params = {}) {
  return downloadCsv("/admin/audit-logs/export.csv", params, "practiceforge-audit-log.csv");
}