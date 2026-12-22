export interface BarRow {
  label: string;
  value: number;
}

interface Props {
  title: string;
  rows: BarRow[];
  /** Shares are worked out against this number (for example, all recalls). */
  total: number;
}

/** Ranked horizontal bars. Every row prints its number, so the list is also its own table. */
export default function BarList({ title, rows, total }: Props) {
  const longest = Math.max(...rows.map((row) => row.value), 1);
  return (
    <section className="card">
      <h3>{title}</h3>
      <ul className="bar-list">
        {rows.map((row) => (
          <li key={row.label}>
            <span className="bar-label">{row.label}</span>
            <span className="bar-track" aria-hidden="true">
              <span className="bar-fill" style={{ width: `${(row.value / longest) * 100}%` }} />
            </span>
            <span className="bar-value">
              {row.value.toLocaleString()} <small>{((row.value / total) * 100).toFixed(1)}%</small>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
