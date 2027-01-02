const COLOR = {
  weak: "bg-red-500",
  developing: "bg-yellow-500",
  strong: "bg-green-500",
  not_enough_data: "bg-gray-300",
};

const LABEL = {
  weak: "weak",
  developing: "developing",
  strong: "strong",
  not_enough_data: "not enough data yet",
};

export default function MasteryBars({ topics }) {
  if (topics.length === 0) {
    return <p className="text-sm text-gray-500">Submit solutions to see your strengths and weaknesses.</p>;
  }
  return (
    <ul className="space-y-3">
      {topics.map((item) => (
        <li key={item.topic} className="text-sm">
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <span className="font-medium">{item.topic}</span>
            <span className="text-xs text-gray-600">
              {item.mastery_score} / 100 · {LABEL[item.level]} · {item.attempts} attempt
              {item.attempts === 1 ? "" : "s"}, {item.failures} failed
            </span>
          </div>
          <div className="h-3 overflow-hidden rounded bg-gray-100" role="img" aria-label={`${item.topic} mastery`}>
            <div className={`h-full ${COLOR[item.level]}`} style={{ width: `${item.mastery_score}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}