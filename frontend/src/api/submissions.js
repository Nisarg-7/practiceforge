import { api } from "./client";

export async function runCode(problemId, code) {
  const { data } = await api.post(`/problems/${problemId}/run`, { code });
  return data;
}

export async function submitCode(problemId, code) {
  const { data } = await api.post(`/problems/${problemId}/submit`, { code });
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