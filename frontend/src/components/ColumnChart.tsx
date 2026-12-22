import { useState } from "react";
import type { BarRow } from "./BarList";

const WIDTH = 640;
const HEIGHT = 240;
const PLOT = { left: 44, right: 8, top: 24, bottom: 26 };

/** A round number at or above the largest value, so the axis ends on a clean tick. */
export function niceMax(value: number): number {
  const atLeastOne = Math.max(value, 1); // an empty chart still needs an axis above zero
  const step = 10 ** Math.floor(Math.log10(atLeastOne));
  return Math.ceil(atLeastOne / step) * step;
}

interface Props {
  title: string;
  rows: BarRow[];
  unit: string;
}

/** One column per row (here: per year), drawn as SVG. Hover or focus a column to read it. */
export default function ColumnChart({ title, rows, unit }: Props) {
  const [active, setActive] = useState<number | null>(null);
  const top = niceMax(Math.max(...rows.map((row) => row.value)));
  const plotWidth = WIDTH - PLOT.left - PLOT.right;
  const plotHeight = HEIGHT - PLOT.top - PLOT.bottom;
  const band = plotWidth / rows.length;
  const barWidth = Math.min(20, band - 2); // thin columns; the rest of the band is air
  const y = (value: number) => PLOT.top + plotHeight * (1 - value / top);
  const largest = rows.reduce((best, row, i) => (row.value > rows[best].value ? i : best), 0);

  return (
    <section className="card">
      <h3>{title}</h3>
      <div className="chart-scroll">
        <div className="chart">
          <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="group" aria-label={title}>
            {[0, 0.25, 0.5, 0.75, 1].map((fraction) => (
              <g key={fraction}>
                <line className={fraction === 0 ? "axis" : "grid"} x1={PLOT.left} x2={WIDTH - PLOT.right}
                      y1={y(top * fraction)} y2={y(top * fraction)} />
                <text className="tick" x={PLOT.left - 6} y={y(top * fraction) + 4} textAnchor="end">
                  {(top * fraction).toLocaleString()}
                </text>
              </g>
            ))}
            {rows.map((row, i) => {
              const x = PLOT.left + band * i + (band - barWidth) / 2;
              const height = PLOT.top + plotHeight - y(row.value);
              const r = Math.min(4, height); // rounded top, square at the baseline
              const label = `${row.label}: ${row.value.toLocaleString()} ${unit}`;
              return (
                <g key={row.label} tabIndex={0} role="img" aria-label={label}
                   onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)}
                   onFocus={() => setActive(i)} onBlur={() => setActive(null)}>
                  {/* the whole band is the hover target, not just the thin column */}
                  <rect x={PLOT.left + band * i} y={PLOT.top} width={band} height={plotHeight} fill="transparent" />
                  <path className={active === i ? "column active" : "column"}
                        d={`M${x},${y(0)} v${-(height - r)} q0,${-r} ${r},${-r} h${barWidth - 2 * r} q${r},0 ${r},${r} v${height - r} z`} />
                  <text className="tick" x={x + barWidth / 2} y={HEIGHT - 8} textAnchor="middle">
                    {row.label}
                  </text>
                  {i === largest && (
                    <text className="value-label" x={x + barWidth / 2} y={y(row.value) - 6} textAnchor="middle">
                      {row.value.toLocaleString()}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
          {active !== null && (
            <div className="tooltip" role="status"
                 style={{ left: `${((PLOT.left + band * (active + 0.5)) / WIDTH) * 100}%` }}>
              <strong>{rows[active].value.toLocaleString()}</strong> {unit} in {rows[active].label}
            </div>
          )}
        </div>
      </div>
      <details>
        <summary>Show as a table</summary>
        <table className="data-table">
          <thead>
            <tr><th scope="col">Year</th><th scope="col">{unit}</th></tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}><td>{row.label}</td><td>{row.value.toLocaleString()}</td></tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}
