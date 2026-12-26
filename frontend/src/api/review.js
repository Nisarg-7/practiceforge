import { api } from "./client";

export async function listReviewItems(params = {}) {
  const { data } = await api.get("/review/explanations", { params });
  return data;
}

export async function getReviewItem(id) {
  const { data } = await api.get(`/review/explanations/${id}`);
  return data;
}

export async function decideReview(id, decision) {
  const { data } = await api.patch(`/review/explanations/${id}`, { decision });
  return data;
}