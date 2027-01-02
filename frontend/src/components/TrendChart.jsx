const WIDTH = 600;
const HEIGHT = 200;
const PAD = { left: 44, right: 12, top: 12, bottom: 28 };

export default function TrendChart({ points, windowSize }) {
  if (points.length < 2) {
    return <p className="text-sm text-gray-500">Make at least 2 graded submissions to see your trend.</p>;
  }

  const innerWidth = WIDTH - PAD.left - PAD.right;
  const innerHeight = HEIGHT - PAD.top - PAD.bottom;
  const x = (index) => PAD.left + (index / (points.length - 1)) * innerWidth;
  const y = (rate) => PAD.top + (1 - rate) * innerHeight;
  const path = points
    .map((p, index) => `${index === 0 ? "M" : "L"}${x(index).toFixed(1)},${y(p.rolling_rate).toFixed(1)}`)
    .join(" ");

  return (
    <div>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`Acceptance rate over your last ${windowSize} submissions, per submission`}
        className="w-full"
      >
        {[0, 0.5, 1].map((level) => (
          <g key={level}>
            <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y(level)} y2={y(level)} stroke="#e5e7eb" />
            <text x={PAD.left - 6} y={y(level) + 4} textAnchor="end" fontSize="11" fill="#6b7280">
              {Math.round(level * 100)}%
            </text>
          </g>
        ))}
        <path d={path} fill="none" stroke="#2563eb" strokeWidth="2" />
        {points.map((p, index) => (
          <circle
            key={p.n}
            cx={x(index)}
            cy={y(p.rolling_rate)}
            r="3.5"
            fill={p.verdict === "ACCEPTED" ? "#16a34a" : "#dc2626"}
          >
            <title>
              {`Submission ${p.n}: ${p.verdict.replaceAll("_", " ").toLowerCase()}, rolling rate ${Math.round(
                p.rolling_rate * 100,
              )}%`}
            </title>
          </circle>
        ))}
        <text x={PAD.left} y={HEIGHT - 8} fontSize="11" fill="#6b7280">
          submission {points[0].n}
        </text>
        <text x={WIDTH - PAD.right} y={HEIGHT - 8} textAnchor="end" fontSize="11" fill="#6b7280">
          submission {points[points.length - 1].n}
        </text>
      </svg>
      <p className="mt-1 text-xs text-gray-500">
        Each point is the acceptance rate of that submission and the {windowSize - 1} before it. Green dots were
        accepted, red dots were not.
      </p>
    </div>
  );
}