import { api } from "./client";

export async function getExplanations(submissionId) {
  const { data } = await api.get(`/submissions/${submissionId}/explanations`);
  return data;
}