import { type FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import type { Delivery, Recall, Subscription, WatchItem } from "../types";

export default function WatchlistPage() {
  const [items, setItems] = useState<WatchItem[]>([]);
  const [matches, setMatches] = useState<Recall[]>([]);
  const [subscriptions, setSubscriptions] = useState<Subscription[]>([]);
  const [deliveries, setDeliveries] = useState<Delivery[]>([]);
  const [kind, setKind] = useState("keyword");
  const [value, setValue] = useState("");
  const [url, setUrl] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function refresh() {
    try {
      const [watch, found, subs, log] = await Promise.all([
        api.watchlist(), api.matches(), api.subscriptions(), api.deliveries(),
      ]);
      setItems(watch);
      setMatches(found);
      setSubscriptions(subs);
      setDeliveries(log);
    } catch (problem) {
      setError((problem as Error).message);
    }
  }
  useEffect(() => {
    refresh();
  }, []);

  /** Run one change, then reload the lists. Shows the server's message if it refuses. */
  async function change(action: () => Promise<string | void>) {
    setError("");
    setMessage("");
    try {
      setMessage((await action()) || "");
      await refresh();
    } catch (problem) {
      setError((problem as Error).message);
    }
  }

  function addItem(event: FormEvent) {
    event.preventDefault();
    change(async () => {
      await api.addWatchItem(kind, value);
      setValue("");
    });
  }

  function addSubscription(event: FormEvent) {
    event.preventDefault();
    change(async () => {
      const created = await api.addSubscription(url);
      setUrl("");
      return `Webhook added. Its signing secret is shown only now: ${created.secret}`;
    });
  }

  return (
    <>
      <h1>Watchlist</h1>
      <p className="muted">
        List the products, firms and states you care about. After each sync, new recalls that match are sent to your
        webhooks.
      </p>
      {error && <p role="alert" className="error">{error}</p>}
      {message && <p role="status" className="notice">{message}</p>}

      <div className="grid-2">
        <section className="card">
          <h2>Watched items</h2>
          <form className="inline-form" onSubmit={addItem}>
            <label>
              Type
              <select value={kind} onChange={(event) => setKind(event.target.value)}>
                <option value="keyword">Keyword</option>
                <option value="firm">Firm</option>
                <option value="state">State</option>
              </select>
            </label>
            <label className="grow">
              Value
              <input value={value} onChange={(event) => setValue(event.target.value)} required minLength={2}
                     maxLength={80} placeholder={kind === "state" ? "WI" : kind === "firm" ? "Firm name" : "sesame"} />
            </label>
            <button type="submit" className="primary">Add</button>
          </form>
          {items.length === 0 && <p className="muted">Nothing on the watchlist yet.</p>}
          <ul className="plain-list">
            {items.map((item) => (
              <li key={item.id}>
                <span><span className="tag">{item.kind}</span> {item.value}</span>
                <button type="button" aria-label={`Remove ${item.kind} ${item.value}`}
                        onClick={() => change(() => api.removeWatchItem(item.id))}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section className="card">
          <h2>Recent matches</h2>
          {matches.length === 0 && <p className="muted">No recent recall matches the watchlist.</p>}
          <ul className="plain-list stacked">
            {matches.map((recall) => (
              <li key={recall.recall_number}>
                <strong>{recall.report_date} · {recall.classification} · {recall.category_label}</strong>
                <span>{recall.product_description.slice(0, 140)}</span>
                <small>
                  {recall.recalling_firm} · matched {recall.matched?.map((m) => `${m.kind} "${m.value}"`).join(", ")}
                </small>
              </li>
            ))}
          </ul>
        </section>

        <section className="card">
          <h2>Webhooks</h2>
          <form className="inline-form" onSubmit={addSubscription}>
            <label className="grow">
              URL to notify
              <input type="url" value={url} onChange={(event) => setUrl(event.target.value)} required
                     placeholder="https://example.org/recall-hook" />
            </label>
            <button type="submit" className="primary">Add</button>
          </form>
          <ul className="plain-list">
            {subscriptions.map((subscription) => (
              <li key={subscription.id}>
                <span className="break">{subscription.url}</span>
                <button type="button" aria-label={`Remove webhook ${subscription.url}`}
                        onClick={() => change(() => api.removeSubscription(subscription.id))}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
          <button type="button" onClick={() => change(async () => {
            const summary = await api.sync();
            return `Sync finished: ${summary.inserted} new, ${summary.updated} updated, ${summary.notified} sent to webhooks.`;
          })}>
            Sync now
          </button>
        </section>

        <section className="card">
          <h2>Delivery log</h2>
          {deliveries.length === 0 && <p className="muted">No webhook has been sent yet.</p>}
          {deliveries.length > 0 && (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">When</th><th scope="col">Recall</th><th scope="col">Try</th>
                    <th scope="col">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {deliveries.map((delivery) => (
                    <tr key={delivery.id}>
                      <td className="nowrap">{delivery.created_at.replace("T", " ").slice(0, 19)}</td>
                      <td className="nowrap">{delivery.recall_number}</td>
                      <td>{delivery.attempt}</td>
                      <td>{delivery.ok ? "Delivered" : `Failed (${delivery.status_code ?? delivery.error})`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
