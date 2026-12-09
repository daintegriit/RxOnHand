/** Hand-rolled SVG: 30 bars and an axis don't justify a charting dependency. */
export default function ForecastChart({
  points,
  onHand,
}: {
  points: { date: string; units: number }[];
  onHand: number;
}) {
  if (points.length === 0) return null;

  const width = 640;
  const height = 150;
  const pad = { left: 34, right: 8, top: 10, bottom: 22 };
  const peak = Math.max(...points.map((p) => p.units), 1);
  const barWidth = (width - pad.left - pad.right) / points.length;

  // Where cumulative demand crosses current stock: the projected stockout.
  let running = 0;
  let stockoutIndex = -1;
  points.forEach((p, i) => {
    running += p.units;
    if (stockoutIndex === -1 && running >= onHand) stockoutIndex = i;
  });

  return (
    <svg viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label="Projected daily demand">
      <line
        x1={pad.left} x2={width - pad.right} y1={height - pad.bottom} y2={height - pad.bottom}
        stroke="var(--rule-strong)"
      />
      <text x={4} y={pad.top + 8} fontSize="11" fill="var(--muted)">{Math.round(peak)}</text>
      <text x={4} y={height - pad.bottom} fontSize="11" fill="var(--muted)">0</text>

      {points.map((point, i) => {
        const barHeight = (point.units / peak) * (height - pad.top - pad.bottom);
        const past = stockoutIndex !== -1 && i >= stockoutIndex;
        return (
          <rect
            key={point.date}
            x={pad.left + i * barWidth + 1}
            y={height - pad.bottom - barHeight}
            width={Math.max(barWidth - 2, 1)}
            height={barHeight}
            fill={past ? "var(--critical)" : "var(--steady)"}
            opacity={past ? 0.75 : 0.9}
          >
            <title>{`${point.date}: ${point.units.toFixed(1)} units`}</title>
          </rect>
        );
      })}

      {stockoutIndex !== -1 && (
        <>
          <line
            x1={pad.left + stockoutIndex * barWidth}
            x2={pad.left + stockoutIndex * barWidth}
            y1={pad.top - 4}
            y2={height - pad.bottom}
            stroke="var(--critical)"
            strokeDasharray="3 3"
          />
          <text
            x={pad.left + stockoutIndex * barWidth + 4}
            y={pad.top + 4}
            fontSize="11"
            fill="var(--critical)"
          >
            stock runs out
          </text>
        </>
      )}

      <text x={pad.left} y={height - 6} fontSize="11" fill="var(--muted)">{points[0].date}</text>
      <text x={width - pad.right} y={height - 6} fontSize="11" fill="var(--muted)" textAnchor="end">
        {points[points.length - 1].date}
      </text>
    </svg>
  );
}
