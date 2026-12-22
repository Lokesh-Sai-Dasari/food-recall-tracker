import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import type { Recall } from "../types";
import DashboardPage from "./DashboardPage";
import SearchPage from "./SearchPage";
import WatchlistPage from "./WatchlistPage";

const RECALL: Recall = {
  recall_number: "H-0264-2027", report_date: "2026-12-16", classification: "Class II", status: "Completed",
  recalling_firm: "Joonsung Trading, Inc.", city: "Portland", state: "OR",
  product_description: "Yakiniku Marinade Sauce packaged in 1-gal jugs", reason_for_recall: "Undeclared Wheat.",
  category: "undeclared_allergen", category_label: "Undeclared allergen", allergens: ["soy", "wheat"],
  distribution_pattern: "Distributed in OR and WA.",
};

/** Replace fetch with a fake backend. `routes` maps "METHOD /path" prefixes to JSON bodies. */
function mockBackend(routes: Record<string, unknown>) {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const key = Object.keys(routes).find((route) => `${method} ${url}`.startsWith(route));
    if (!key) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    return new Response(JSON.stringify(routes[key]), { status: 200 });
  }));
  return calls;
}

test("SearchPage sends the filters, lists results and opens the detail panel", async () => {
  const calls = mockBackend({
    "GET /api/categories": [{ category: "listeria", label: "Listeria" }],
    "GET /api/recalls/H-0264-2027": RECALL,
    "GET /api/recalls?": { total: 1, page: 1, page_size: 25, pages: 1, items: [RECALL] },
  });
  render(<SearchPage />);
  expect(await screen.findByText("1 recalls found")).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("Search text"), "marinade");
  await userEvent.selectOptions(screen.getByLabelText("State of the firm"), "OR");
  await userEvent.click(screen.getByRole("button", { name: "Search" }));
  await waitFor(() => expect(calls.at(-1)?.url).toBe("/api/recalls?page=1&q=marinade&state=OR"));

  const row = screen.getByRole("row", { name: /Joonsung Trading/ });
  expect(within(row).getByText("soy, wheat")).toBeInTheDocument();
  await userEvent.click(within(row).getByRole("button", { name: "Details for H-0264-2027" }));
  const panel = await screen.findByRole("complementary", { name: "Recall H-0264-2027" });
  expect(await within(panel).findByText("Distributed in OR and WA.")).toBeInTheDocument();
  await userEvent.click(within(panel).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
});

test("SearchPage shows the server's message when a search fails", async () => {
  vi.stubGlobal("fetch", vi.fn(async () =>
    new Response(JSON.stringify({ detail: "date_from must not be after date_to" }), { status: 422 })));
  render(<SearchPage />);
  expect(await screen.findByRole("alert")).toHaveTextContent("date_from must not be after date_to");
});

test("DashboardPage shows headline numbers and can count by event", async () => {
  mockBackend({
    "GET /api/stats": {
      total: 200, events: 50, first_report_date: "2012-06-20", last_report_date: "2026-12-16",
      by_year: [{ year: "2025", recalls: 120, events: 30, class_i: 60 }, { year: "2026", recalls: 80, events: 20, class_i: 40 }],
      by_class: [{ classification: "Class I", recalls: 100, events: 10 }, { classification: "Class II", recalls: 100, events: 40 }],
      by_state: [{ state: "CA", recalls: 200, events: 50 }],
      by_category: [
        { category: "listeria", label: "Listeria", recalls: 150, events: 10 },
        { category: "undeclared_allergen", label: "Undeclared allergen", recalls: 50, events: 40 },
      ],
      by_allergen: [{ allergen: "milk", recalls: 30, events: 25 }],
    },
  });
  render(<DashboardPage />);
  const classTile = (await screen.findByText("Class I (most serious)")).parentElement!;
  expect(within(classTile).getByText("50.0%")).toBeInTheDocument();
  const allergenTile = screen.getByText("Undeclared allergens").parentElement!;
  expect(within(allergenTile).getByText("25.0%")).toBeInTheDocument();

  // By event the picture flips: allergens are 40 of 50 events.
  await userEvent.click(screen.getByLabelText("Recall events"));
  expect(within(allergenTile).getByText("80.0%")).toBeInTheDocument();
  expect(within(classTile).getByText("20.0%")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Recall events per year" })).toBeInTheDocument();
});

test("WatchlistPage adds an item and lists it", async () => {
  const items: unknown[] = [];
  const calls = mockBackend({
    "GET /api/watchlist/matches": [], "GET /api/subscriptions": [], "GET /api/deliveries": [],
    "GET /api/watchlist": items,
    "POST /api/watchlist": { id: 1, kind: "keyword", value: "sesame" },
  });
  render(<WatchlistPage />);
  expect(await screen.findByText("Nothing on the watchlist yet.")).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("Value"), "sesame");
  items.push({ id: 1, kind: "keyword", value: "sesame" }); // what the backend will list after the POST
  await userEvent.click(screen.getAllByRole("button", { name: "Add" })[0]);

  expect(await screen.findByRole("button", { name: "Remove keyword sesame" })).toBeInTheDocument();
  expect(calls.find((call) => call.method === "POST")).toMatchObject({
    url: "/api/watchlist", body: { kind: "keyword", value: "sesame" },
  });
  expect(screen.getByLabelText("Value")).toHaveValue("");
});
