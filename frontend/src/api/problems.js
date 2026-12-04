import { api } from "./client";

export async function listProblems(params = {}) {
  const { data } = await api.get("/problems", { params });
  return data;
}

export async function listTopics() {
  const { data } = await api.get("/topics");
  return data;
}

export async function getProblem(id) {
  const { data } = await api.get(`/problems/${id}`);
  return data;
}

export async function createProblem(body) {
  const { data } = await api.post("/problems", body);
  return data;
}

export async function updateProblem(id, body) {
  const { data } = await api.put(`/problems/${id}`, body);
  return data;
}

export async function addTestCase(problemId, body) {
  const { data } = await api.post(`/problems/${problemId}/test-cases`, body);
  return data;
}