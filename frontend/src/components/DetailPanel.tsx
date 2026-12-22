import { useEffect, useState } from "react";
import { api } from "../api";
import type { Recall } from "../types";

interface Props {
  recallNumber: string;
  onClose: () => void;
}

/** Everything FDA published about one recall. */
export default function DetailPanel({ recallNumber, onClose }: Props) {
  const [recall, setRecall] = useState<Recall | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setRecall(null);
    setError("");
    api.recall(recallNumber).then(setRecall).catch((problem: Error) => setError(problem.message));
  }, [recallNumber]);

  const rows: [string, string | null | undefined][] = recall
    ? [
        ["Product", recall.product_description],
        ["Reason", recall.reason_for_recall],
        ["Reason category", [recall.category_label, ...recall.allergens].join(" · ")],
        ["Class", recall.classification],
        ["Status", recall.status],
        ["Firm", `${recall.recalling_firm} — ${[recall.city, recall.state, recall.country].filter(Boolean).join(", ")}`],
        ["Distributed to", recall.distribution_pattern],
        ["Quantity", recall.product_quantity],
        ["Lot codes", recall.code_info],
        ["Recall started", recall.recall_initiation_date],
        ["Reported by FDA", recall.report_date],
        ["Ended", recall.termination_date],
        ["Type", recall.voluntary_mandated],
      ]
    : [];

  return (
    <aside className="card detail" aria-label={`Recall ${recallNumber}`}>
      <div className="detail-head">
        <h2>Recall {recallNumber}</h2>
        <button type="button" onClick={onClose}>Close</button>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      {!recall && !error && <p className="muted">Loading…</p>}
      <dl>
        {rows.filter(([, value]) => value).map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </aside>
  );
}
