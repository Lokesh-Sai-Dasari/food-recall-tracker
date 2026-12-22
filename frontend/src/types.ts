// Shapes of the JSON the backend returns.

export interface Recall {
  recall_number: string;
  report_date: string;
  classification: string;
  status: string;
  recalling_firm: string;
  city: string;
  state: string;
  product_description: string;
  reason_for_recall: string;
  category: string;
  category_label: string;
  allergens: string[];
  // Only on the detail response:
  country?: string;
  product_quantity?: string;
  distribution_pattern?: string;
  code_info?: string;
  voluntary_mandated?: string;
  recall_initiation_date?: string | null;
  termination_date?: string | null;
  matched?: { kind: string; value: string }[];
}

export interface SearchResult {
  total: number;
  page: number;
  page_size: number;
  pages: number;
  items: Recall[];
}

export interface Filters {
  q: string;
  state: string;
  classification: string;
  status: string;
  category: string;
  firm: string;
  date_from: string;
  date_to: string;
}

/** Every stats row carries both ways of counting: product records and recall events. */
export interface Counted {
  recalls: number;
  events: number;
}
export type Measure = keyof Counted;

export interface Stats {
  total: number; // product records
  events: number; // distinct recall events
  first_report_date: string;
  last_report_date: string;
  by_year: (Counted & { year: string; class_i: number })[];
  by_class: (Counted & { classification: string })[];
  by_state: (Counted & { state: string })[];
  by_category: (Counted & { category: string; label: string })[];
  by_allergen: (Counted & { allergen: string })[];
}

export interface WatchItem {
  id: number;
  kind: "keyword" | "firm" | "state";
  value: string;
}

export interface Subscription {
  id: number;
  url: string;
  secret?: string; // present only in the response to "create"
}

export interface Delivery {
  id: number;
  subscription_id: number;
  recall_number: string;
  attempt: number;
  status_code: number | null;
  ok: number;
  error: string | null;
  created_at: string;
}
