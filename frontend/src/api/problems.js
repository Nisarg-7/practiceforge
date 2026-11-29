import { api } from "./client";

export async function listProblems(params = {}) {
  const { data } = await api.get("/problems", { params });
  return data;
}