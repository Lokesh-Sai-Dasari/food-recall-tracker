import { type FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import DetailPanel from "../components/DetailPanel";
import Pagination from "../components/Pagination";
import type { Filters, SearchResult } from "../types";

const EMPTY: Filters = {
  q: "", state: "", classification: "", status: "", category: "", firm: "", date_from: "", date_to: "",
};
const STATES = (
  "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY " +
  "NC ND OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY"
).split(" ");

export default function SearchPage() {
  const [draft, setDraft] = useState<Filters>(EMPTY); // what is typed in the form
  const [applied, setApplied] = useState<Filters>(EMPTY); // what the results below show
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [categories, setCategories] = useState<{ category: string; label: string }[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.categories().then(setCategories).catch(() => setCategories([]));
  }, []);

  useEffect(() => {
    let cancelled = false; // ignore an answer that arrives after a newer search started
    setLoading(true);
    api.search(applied, page)
      .then((data) => {
        if (!cancelled) {
          setResult(data);
          setError("");
        }
      })
      .catch((problem: Error) => !cancelled && setError(problem.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [applied, page]);

  const set = (key: keyof Filters) => (event: { target: { value: string } }) =>
    setDraft({ ...draft, [key]: event.target.value });

  function submit(event: FormEvent) {
    event.preventDefault();
    setPage(1);
    setApplied(draft);
  }

  function clear() {
    setDraft(EMPTY);
    setApplied(EMPTY);
    setPage(1);
  }

  return (
    <>
      <h1>Search food recalls</h1>
      <form className="filters card" onSubmit={submit} role="search">
        <label className="wide">
          Search text
          <input type="search" value={draft.q} onChange={set("q")} maxLength={200}
                 placeholder="Product, reason or firm, e.g. peanut butter" />
        </label>
        <label>
          Firm name
          <input type="text" value={draft.firm} onChange={set("firm")} maxLength={100} />
        </label>
        <label>
          State of the firm
          <select value={draft.state} onChange={set("state")}>
            <option value="">Any state</option>
            {STATES.map((state) => <option key={state}>{state}</option>)}
          </select>
        </label>
        <label>
          Class
          <select value={draft.classification} onChange={set("classification")}>
            <option value="">Any class</option>
            <option value="Class I">Class I (most serious)</option>
            <option value="Class II">Class II</option>
            <option value="Class III">Class III</option>
          </select>
        </label>
        <label>
          Status
          <select value={draft.status} onChange={set("status")}>
            <option value="">Any status</option>
            <option>Ongoing</option>
            <option>Completed</option>
            <option>Terminated</option>
          </select>
        </label>
        <label>
          Reason
          <select value={draft.category} onChange={set("category")}>
            <option value="">Any reason</option>
            {categories.map((c) => <option key={c.category} value={c.category}>{c.label}</option>)}
          </select>
        </label>
        <label>
          Reported from
          <input type="date" value={draft.date_from} onChange={set("date_from")} />
        </label>
        <label>
          Reported to
          <input type="date" value={draft.date_to} onChange={set("date_to")} />
        </label>
        <div className="actions">
          <button type="submit" className="primary">Search</button>
          <button type="button" onClick={clear}>Clear</button>
        </div>
      </form>

      {error && <p role="alert" className="error">{error}</p>}
      <p role="status" className="muted">
        {result ? `${result.total.toLocaleString()} recalls found` : "Loading recalls…"}
      </p>

      <div className={selected ? "results with-detail" : "results"}>
        {result && result.items.length > 0 && (
          <div>
            <div className="table-scroll" style={{ opacity: loading ? 0.6 : 1 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Reported</th>
                    <th scope="col">Class</th>
                    <th scope="col">Firm</th>
                    <th scope="col">Product</th>
                    <th scope="col">Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {result.items.map((recall) => (
                    <tr key={recall.recall_number} aria-selected={recall.recall_number === selected}>
                      <td className="nowrap">{recall.report_date}</td>
                      <td className="nowrap">
                        <span className={`class-dot ${recall.classification.replace(" ", "-").toLowerCase()}`} />
                        {recall.classification}
                      </td>
                      <td>
                        {recall.recalling_firm}
                        <small>{[recall.city, recall.state].filter(Boolean).join(", ")}</small>
                      </td>
                      <td>
                        <button type="button" className="link" onClick={() => setSelected(recall.recall_number)}
                                aria-label={`Details for ${recall.recall_number}`}>
                          {recall.product_description.slice(0, 110)}
                          {recall.product_description.length > 110 && "…"}
                        </button>
                      </td>
                      <td>
                        {recall.category_label}
                        {recall.allergens.length > 0 && <small>{recall.allergens.join(", ")}</small>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={result.page} pages={result.pages} onChange={setPage} />
          </div>
        )}
        {selected && <DetailPanel recallNumber={selected} onClose={() => setSelected(null)} />}
      </div>
    </>
  );
}
