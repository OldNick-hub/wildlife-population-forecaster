import { useState } from "react";
import type { SimHistoryPoint } from "@/lib/leslieClient";

interface TrajectoryProps {
  unharvested: SimHistoryPoint[];
  harvested: SimHistoryPoint[];
  harvRate: number;
}

function formatCompact(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return n.toFixed(0);
}

export function PopulationTrajectoryChart({ unharvested, harvested, harvRate }: TrajectoryProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const width = 640;
  const height = 240;
  const padL = 50;
  const padR = 16;
  const padT = 16;
  const padB = 32;

  const allVals = [...unharvested, ...harvested].map((d) => d.total_pop);
  const maxVal = Math.max(10, ...allVals) * 1.08;
  const maxYr = Math.max(1, unharvested[unharvested.length - 1]?.year ?? 50);

  const xPos = (yr: number) => padL + (yr / maxYr) * (width - padL - padR);
  const yPos = (val: number) => height - padB - (val / maxVal) * (height - padT - padB);

  const buildPath = (pts: SimHistoryPoint[]) =>
    pts.map((p, i) => `${i === 0 ? "M" : "L"}${xPos(p.year).toFixed(1)},${yPos(p.total_pop).toFixed(1)}`).join(" ");

  const activeIdx = hoverIdx ?? unharvested.length - 1;
  const activeU = unharvested[activeIdx];
  const activeH = harvested[activeIdx];

  return (
    <div className="vellum-card rounded-2xl p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2 pb-4">
        <div>
          <h3 className="font-editorial text-xl font-medium text-[#142018]">
            Total Animals Over {maxYr} Years
          </h3>
          <p className="text-xs text-[#516256]">
            Shows total animals from Year 0 to Year {maxYr} — green is with no hunting, orange is with {(harvRate * 100).toFixed(0)}% hunting.
          </p>
        </div>
        <div className="flex items-center gap-4 text-xs text-[#516256]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#1e5637]" />
            No Hunting
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#b36b16]" />
            With Hunting
          </span>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`Line chart showing total animals from Year 0 to Year ${maxYr} with and without hunting`}
        className="w-full overflow-visible"
        onMouseLeave={() => setHoverIdx(null)}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((t) => {
          const val = maxVal * t;
          const y = yPos(val);
          return (
            <g key={t}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="rgba(20,32,24,0.08)" />
              <text x={padL - 8} y={y + 4} textAnchor="end" className="fill-[#516256] text-[10px] font-mono-num">
                {formatCompact(val)}
              </text>
            </g>
          );
        })}

        {[0, Math.round(maxYr * 0.25), Math.round(maxYr * 0.5), Math.round(maxYr * 0.75), maxYr].map((yr) => (
          <text
            key={yr}
            x={xPos(yr)}
            y={height - 10}
            textAnchor="middle"
            className="fill-[#516256] text-[10px] font-mono-num"
          >
            Yr {yr}
          </text>
        ))}

        <path d={buildPath(unharvested)} fill="none" stroke="#1e5637" strokeWidth="2" strokeLinecap="round" />
        <path
          d={buildPath(harvested)}
          fill="none"
          stroke="#b36b16"
          strokeWidth="2"
          strokeDasharray={harvRate === 0 ? "4 4" : undefined}
          strokeLinecap="round"
        />

        {activeU && activeH && (
          <g>
            <line
              x1={xPos(activeU.year)}
              y1={padT}
              x2={xPos(activeU.year)}
              y2={height - padB}
              stroke="rgba(20,32,24,0.18)"
              strokeDasharray="3 3"
            />
            <circle cx={xPos(activeU.year)} cy={yPos(activeU.total_pop)} r="4" fill="#1e5637" stroke="#f8f9f5" strokeWidth="1.5" />
            <circle cx={xPos(activeH.year)} cy={yPos(activeH.total_pop)} r="4" fill="#b36b16" stroke="#f8f9f5" strokeWidth="1.5" />
          </g>
        )}

        {unharvested.map((pt, i) => {
          const colW = (width - padL - padR) / Math.max(1, unharvested.length);
          return (
            <rect
              key={pt.year}
              x={xPos(pt.year) - colW / 2}
              y={padT}
              width={Math.max(4, colW)}
              height={height - padT - padB}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
            />
          );
        })}
      </svg>

      {activeU && activeH && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#142018]/10 pt-3 text-xs text-[#516256]">
          <span className="font-medium text-[#142018]">Year {activeU.year}</span>
          <span className="font-mono-num">
            No Hunting: <strong className="text-[#1e5637]">{activeU.total_pop.toFixed(0)} animals</strong>
          </span>
          <span className="font-mono-num">
            With Hunting: <strong className="text-[#b36b16]">{activeH.total_pop.toFixed(0)} animals</strong>
          </span>
        </div>
      )}
    </div>
  );
}

interface SharesProps {
  labels: string[];
  year0Shares: number[];
  finalShares: number[];
  years: number;
}

export function AgeSharesComparison({ labels, year0Shares, finalShares, years }: SharesProps) {
  return (
    <div className="vellum-card rounded-2xl p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2 pb-4">
        <div>
          <h3 className="font-editorial text-xl font-medium text-[#142018]">
            How Age Groups Make Up the Herd
          </h3>
          <p className="text-xs text-[#516256]">
            Shows what share of the animals belong to each age group at the start vs. after {years} years.
          </p>
        </div>
        <div className="flex items-center gap-3 text-xs text-[#516256]">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm bg-[#142018]/30" /> Start
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm bg-[#1e5637]" /> Year {years}
          </span>
        </div>
      </div>

      <div className="space-y-4">
        {labels.map((label, i) => {
          const s0 = (year0Shares[i] ?? 0) * 100;
          const sf = (finalShares[i] ?? 0) * 100;
          return (
            <div key={`${label}-${i}`} className="space-y-1.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-medium text-[#142018]">{label}</span>
                <span className="font-mono-num text-[#516256]">
                  {s0.toFixed(0)}% at start → <strong className="text-[#142018]">{sf.toFixed(0)}% at Year {years}</strong>
                </span>
              </div>
              <div className="space-y-1">
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#142018]/10">
                  <div className="h-full rounded-full bg-[#142018]/30" style={{ width: `${Math.min(100, s0)}%` }} />
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#142018]/10">
                  <div className="h-full rounded-full bg-[#1e5637]" style={{ width: `${Math.min(100, sf)}%` }} />
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
