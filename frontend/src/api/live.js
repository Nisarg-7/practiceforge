import { api } from "./client";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1";

async function createWsTicket(submissionId) {
  // One-time ticket: browsers cannot send an Authorization header on a WebSocket.
  const { data } = await api.post(`/submissions/${submissionId}/ws-ticket`);
  return data.ticket;
}

/**
 * Follow one submission live. Calls onEvent for every message
 * ({type: "snapshot" | "status" | "case" | "done"}).
 * Resolves true when the "done" event arrived, false if the connection ended earlier.
 * Rejects if no ticket could be created (the caller falls back to polling).
 */
export async function watchSubmission(submissionId, onEvent, signal) {
  const ticket = await createWsTicket(submissionId);
  const wsUrl =
    API_URL.replace(/^http/, "ws") +
    `/ws/submissions/${submissionId}?ticket=${encodeURIComponent(ticket)}`;

  return new Promise((resolve) => {
    let finished = false;
    const socket = new WebSocket(wsUrl);

    signal?.addEventListener("abort", () => {
      socket.close();
      resolve(false);
    });
    socket.onmessage = (message) => {
      let event;
      try {
        event = JSON.parse(message.data);
      } catch {
        return; // ignore anything that is not JSON
      }
      if (event.type === "ping") return;
      if (event.type === "done") finished = true;
      onEvent(event);
    };
    socket.onclose = () => resolve(finished);
    socket.onerror = () => {}; // onclose always follows, and the caller falls back to polling
  });
}