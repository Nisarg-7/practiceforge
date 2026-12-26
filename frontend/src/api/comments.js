import { api } from "./client";

export async function listComments(submissionId) {
  const { data } = await api.get(`/submissions/${submissionId}/comments`);
  return data;
}

export async function addComment(submissionId, lineNumber, body) {
  const { data } = await api.post(`/submissions/${submissionId}/comments`, {
    line_number: lineNumber,
    body,
  });
  return data;
}

export async function deleteComment(commentId) {
  await api.delete(`/comments/${commentId}`);
}