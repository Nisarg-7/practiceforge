import { api } from "./client";

export async function getUnreadCount() {
  const { data } = await api.get("/notifications/unread-count");
  return data.unread;
}

export async function listNotifications(params = {}) {
  const { data } = await api.get("/notifications", { params });
  return data;
}

export async function markRead(id) {
  const { data } = await api.patch(`/notifications/${id}/read`);
  return data;
}

export async function markAllRead() {
  const { data } = await api.post("/notifications/read-all");
  return data;
}

// Security: only internal paths are ever navigated to (the API also guarantees this).
export function internalPath(link) {
  return typeof link === "string" && link.startsWith("/") && !link.startsWith("//") ? link : null;
}