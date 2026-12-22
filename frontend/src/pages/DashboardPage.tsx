import { useEffect, useState } from "react";
import { api } from "../api";
import BarList from "../components/BarList";
import ColumnChart from "../components/ColumnChart";
import type { Measure, Stats } from "../types";

const percent = (part: number, whole: number) => `${((part / whole) * 100).toFixed(1)}%`;

export default function DashboardPage() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState("");
  // FDA lists each recalled product separately; one event can cover hundreds of products.
  const [measure, setMeasure] = useState<Measure>("recalls");

  useEffect(() => {
    api.stats().then(setStats).catch((problem: Error) => setError(problem.message));
  }, []);

  if (error) return <p role="alert" className="error">{error}</p>;
  if (!stats) return <p className="muted">Loading statistics…</p>;

  const unit = measure === "recalls" ? "recalled products" : "recall events";
  const all = measure === "recalls" ? stats.total : stats.events;
  const classI = stats.by_class.find((row) => row.classification === "Class I")?.[measure] ?? 0;
  const allergen = stats.by_category.find((row) => row.category === "undeclared_allergen")?.[measure] ?? 0;

  return (
    <>
      <h1>Dashboard</h1>
      <fieldset className="toggle">
        <legend>Count by</legend>
        <label>
          <input type="radio" name="measure" checked={measure === "recalls"} onChange={() => setMeasure("recalls")} />
          Recalled products
        </label>
        <label>
          <input type="radio" name="measure" checked={measure === "events"} onChange={() => setMeasure("events")} />
          Recall events
        </label>
      </fieldset>

      <div className="tiles">
        <div className="card tile">
          <span>Recalled products</span>
          <strong>{stats.total.toLocaleString()}</strong>
          <small>{stats.first_report_date} to {stats.last_report_date}</small>
        </div>
        <div className="card tile">
          <span>Recall events</span>
          <strong>{stats.events.toLocaleString()}</strong>
          <small>{(stats.total / stats.events).toFixed(1)} products per event on average</small>
        </div>
        <div className="card tile">
          <span>Class I (most serious)</span>
          <strong>{percent(classI, all)}</strong>
          <small>{classI.toLocaleString()} {unit}</small>
        </div>
        <div className="card tile">
          <span>Undeclared allergens</span>
          <strong>{percent(allergen, all)}</strong>
          <small>{allergen.toLocaleString()} {unit}</small>
        </div>
      </div>

      <ColumnChart title={`${measure === "recalls" ? "Recalled products" : "Recall events"} per year`} unit={unit}
                   rows={stats.by_year.map((row) => ({ label: row.year, value: row[measure] }))} />
      <div className="grid-2">
        <BarList title="Why food is recalled" total={all}
                 rows={stats.by_category.map((row) => ({ label: row.label, value: row[measure] }))
                   .sort((a, b) => b.value - a.value)} />
        <BarList title="Which allergens go undeclared" total={allergen}
                 rows={stats.by_allergen.map((row) => ({ label: row.allergen, value: row[measure] }))
                   .sort((a, b) => b.value - a.value)} />
        <BarList title="By class" total={all}
                 rows={stats.by_class.map((row) => ({ label: row.classification, value: row[measure] }))} />
        <BarList title="Top 10 states (where the recalling firm is)" total={all}
                 rows={stats.by_state.map((row) => ({ label: row.state, value: row[measure] }))
                   .sort((a, b) => b.value - a.value).slice(0, 10)} />
      </div>
      <p className="muted">
        Years follow the FDA report date. 2012 starts in June. Reasons come from keyword rules, so a small share is
        misfiled. A recall can name several allergens.
      </p>
    </>
  );
}
