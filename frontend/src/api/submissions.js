import { api } from "./client";

// Grading starts one container per test, so allow up to 2 minutes.
const GRADING_TIMEOUT_MS = 120000;

export async function runCode(problemId, code) {
  const { data } = await api.post(
    `/problems/${problemId}/run`,
    { code },
    { timeout: GRADING_TIMEOUT_MS },
  );
  return data;
}

export async function submitCode(problemId, code) {
  const { data } = await api.post(
    `/problems/${problemId}/submit`,
    { code },
    { timeout: GRADING_TIMEOUT_MS },
  );
  return data;
}

export async function listSubmissions(params = {}) {
  const { data } = await api.get("/submissions", { params });
  return data;
}

export async function getSubmission(id) {
  const { data } = await api.get(`/submissions/${id}`);
  return data;
}