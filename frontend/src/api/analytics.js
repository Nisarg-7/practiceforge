import { api } from "./client";

export async function getProgress(days = 30) {
  const { data } = await api.get("/analytics/progress", { params: { days } });
  return data;
}

export async function getMastery() {
  const { data } = await api.get("/analytics/mastery");
  return data;
}