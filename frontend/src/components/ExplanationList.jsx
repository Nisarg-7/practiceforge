import { useEffect, useState } from "react";

import { getExplanations } from "../api/explanations";

export default function ExplanationList({ submissionId }) {
  const [result, setResult] = useState(null); // { key, items }

  useEffect(() => {
    let cancelled = false;
    getExplanations(submissionId)
      .then((items) => {
        if (!cancelled) setResult({ key: submissionId, items });
      })
      .catch(() => {
        // Help is optional: if it cannot be loaded, the verdict is still shown.
        if (!cancelled) setResult({ key: submissionId, items: [] });
      });
    return () => {
      cancelled = true;
    };
  }, [submissionId]);

  if (result?.key !== submissionId || result.items.length === 0) return null;

  return (
    <section className="space-y-3 rounded border border-indigo-200 bg-indigo-50 p-4 text-sm">
      <h3 className="font-semibold">Help with your failure</h3>
      {result.items.map((item) => (
        <div key={item.id} className="space-y-1">
          <p className="text-xs text-gray-600">
            Test #{item.test_position}
            {item.is_hidden ? " (hidden)" : ""} ·{" "}
            {item.source === "AI"
              ? `AI explanation (${item.model_name})`
              : "Automatic explanation (template)"}
            {item.review_status !== "APPROVED" && (
              <span className="ml-2 rounded bg-yellow-100 px-1 text-yellow-800">
                {item.review_status.toLowerCase()}: students do not see this yet
              </span>
            )}
          </p>
          {/* Plain text: React escapes it, so explanation text can never inject HTML. */}
          <p className="whitespace-pre-wrap">{item.explanation}</p>
          <p className="whitespace-pre-wrap text-indigo-900">Hint: {item.hint}</p>
        </div>
      ))}
      <p className="text-xs text-gray-500">Explanations are help only. They never change your verdict.</p>
    </section>
  );
}