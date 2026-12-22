// Every call to the backend goes through this file.
import type { Delivery, Filters, Recall, SearchResult, Stats, Subscription, WatchItem } from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) {
    // FastAPI puts the reason in "detail": a string, or a list of validation problems.
    const body = await response.json().catch(() => ({}));
    const detail = Array.isArray(body.detail)
      ? body.detail.map((problem: { msg: string }) => problem.msg).join("; ")
      : body.detail;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export const api = {
  search(filters: Filters, page: number): Promise<SearchResult> {
    const params = new URLSearchParams({ page: String(page) });
    for (const [key, value] of Object.entries(filters)) {
      if (value.trim()) params.set(key, value.trim()); // leave empty filters out
    }
    return request(`/api/recalls?${params}`);
  },
  recall: (recallNumber: string) => request<Recall>(`/api/recalls/${encodeURIComponent(recallNumber)}`),
  categories: () => request<{ category: string; label: string }[]>("/api/categories"),
  stats: () => request<Stats>("/api/stats"),
  watchlist: () => request<WatchItem[]>("/api/watchlist"),
  addWatchItem: (kind: string, value: string) => send<WatchItem>("POST", "/api/watchlist", { kind, value }),
  removeWatchItem: (id: number) => send<void>("DELETE", `/api/watchlist/${id}`),
  matches: () => request<Recall[]>("/api/watchlist/matches"),
  subscriptions: () => request<Subscription[]>("/api/subscriptions"),
  addSubscription: (url: string) => send<Subscription>("POST", "/api/subscriptions", { url }),
  removeSubscription: (id: number) => send<void>("DELETE", `/api/subscriptions/${id}`),
  deliveries: () => request<Delivery[]>("/api/deliveries?limit=20"),
  sync: () => send<{ inserted: number; updated: number; notified: number }>("POST", "/api/sync"),
};
