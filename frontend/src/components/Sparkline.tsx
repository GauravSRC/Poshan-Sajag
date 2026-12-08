// WHZ trend with the −2 (moderate) and −3 (severe) reference lines. Plain SVG, no chart library.
import type { GrowthPoint } from "../lib/api/types";

export function Sparkline({ points, width = 320, height = 120, label }: { points: Pick<GrowthPoint, "date" | "whz">[]; width?: number; height?: number; label: string }) {
  const pts = points.filter((p) => p.whz !== null) as { date: string; whz: number }[];
  if (pts.length < 2) return <p className="text-sm text-slate-600">—</p>;
  const pad = { l: 28, r: 8, t: 8, b: 18 };
  const ys = pts.map((p) => p.whz);
  const lo = Math.min(-3.5, ...ys) - 0.2, hi = Math.max(0.5, ...ys) + 0.2;
  const t0 = Date.parse(pts[0]!.date), t1 = Date.parse(pts[pts.length - 1]!.date);
  const x = (d: string) => pad.l + ((Date.parse(d) - t0) / Math.max(1, t1 - t0)) * (width - pad.l - pad.r);
  const y = (v: number) => pad.t + ((hi - v) / (hi - lo)) * (height - pad.t - pad.b);
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(p.date).toFixed(1)},${y(p.whz).toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1]!;
  const summary = `${label}: ${pts.map((p) => p.whz.toFixed(1)).join(", ")}`;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="h-auto w-full" role="img" aria-label={summary}>
      <rect x={pad.l} y={y(-2)} width={width - pad.l - pad.r} height={Math.max(0, y(-3) - y(-2))} fill="#ec835a" opacity={0.12} />
      <rect x={pad.l} y={y(-3)} width={width - pad.l - pad.r} height={Math.max(0, y(lo) - y(-3))} fill="#d03b3b" opacity={0.1} />
      {[0, -2, -3].map((v) => (
        <g key={v}>
          <line x1={pad.l} x2={width - pad.r} y1={y(v)} y2={y(v)} stroke={v === 0 ? "#cbd5e1" : v === -2 ? "#c2410c" : "#d03b3b"}
            strokeDasharray={v === 0 ? "2 3" : "5 3"} strokeWidth={1} />
          <text x={pad.l - 4} y={y(v) + 4} textAnchor="end" fontSize="10" fill="#475569">{v === 0 ? "0" : `−${-v}`}</text>
        </g>
      ))}
      <path d={path} fill="none" stroke="#0d366b" strokeWidth={2} />
      {pts.map((p) => <circle key={p.date} cx={x(p.date)} cy={y(p.whz)} r={2.5} fill="#0d366b" />)}
      <circle cx={x(last.date)} cy={y(last.whz)} r={4.5} fill="#eb6834" stroke="#fff" strokeWidth={1.5} />
      <text x={pad.l} y={height - 4} fontSize="10" fill="#475569">{pts[0]!.date.slice(0, 7)}</text>
      <text x={width - pad.r} y={height - 4} fontSize="10" fill="#475569" textAnchor="end">{last.date.slice(0, 7)}</text>
    </svg>
  );
}
