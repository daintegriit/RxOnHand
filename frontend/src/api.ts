const BASE = "";

let token: string | null = localStorage.getItem("rxonhand_token");
let refreshToken: string | null = localStorage.getItem("rxonhand_refresh");
let storeId: number | null = Number(localStorage.getItem("rxonhand_store")) || null;

export function setStore(id: number | null) {
  storeId = id;
  if (id) localStorage.setItem("rxonhand_store", String(id));
  else localStorage.removeItem("rxonhand_store");
}

export function getStore() {
  return storeId;
}

/** Staff reads are always about one counter. Append it unless the caller set it. */
function scoped(path: string) {
  if (!storeId) return path;
  return path + (path.includes("?") ? "&" : "?") + `store_id=${storeId}`;
}

export function setToken(value: string | null) {
  token = value;
  if (value) localStorage.setItem("rxonhand_token", value);
  else localStorage.removeItem("rxonhand_token");
}

function setRefreshToken(value: string | null) {
  refreshToken = value;
  if (value) localStorage.setItem("rxonhand_refresh", value);
  else localStorage.removeItem("rxonhand_refresh");
}

export function signOut() {
  setToken(null);
  setRefreshToken(null);
}

export function hasToken() {
  return Boolean(token);
}

/** One refresh in flight at a time. Without this, a page that fires six
 *  requests on mount would run six refreshes and five of them would race. */
let inFlightRefresh: Promise<boolean> | null = null;

async function refreshAccessToken(): Promise<boolean> {
  if (!refreshToken) return false;
  if (inFlightRefresh) return inFlightRefresh;

  inFlightRefresh = (async () => {
    try {
      const response = await fetch("/api/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) {
        signOut();
        return false;
      }
      const data = (await response.json()) as TokenPair;
      setToken(data.access_token);
      setRefreshToken(data.refresh_token);
      return true;
    } catch {
      return false;
    } finally {
      inFlightRefresh = null;
    }
  })();

  return inFlightRefresh;
}

/** An HTTP failure, with the body's `detail` kept rather than stringified.
 *
 *  FastAPI's `detail` is not always a string -- the assistant's 503 carries
 *  `{error, queries}` so a client can offer the queries without a second round
 *  trip. The previous code interpolated it straight into an Error message,
 *  which rendered "[object Object]" to the user and threw away the payload
 *  that would have told them what to do instead.
 */
export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, detail: unknown) {
    const message =
      typeof detail === "string"
        ? detail
        : (detail as { error?: string } | null)?.error ?? `Request failed (${status}).`;
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init: RequestInit = {}, retrying = false): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init.headers ?? {}),
    },
  });

  // Access tokens are short-lived now, so a 401 usually means "expired", not
  // "signed out". Try one refresh before giving up; `retrying` stops a loop
  // when the refresh succeeds but the endpoint still refuses (e.g. a 401 that
  // is really a role problem).
  if (response.status === 401 && !retrying) {
    if (await refreshAccessToken()) return request<T>(path, init, true);
    signOut();
    throw new Error("Session expired. Sign in again.");
  }
  if (response.status === 401) {
    signOut();
    throw new Error("Session expired. Sign in again.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, body.detail);
  }
  return response.json() as Promise<T>;
}

export const api = {
  async login(email: string, password: string) {
    const body = new URLSearchParams({ username: email, password });
    const response = await fetch("/api/auth/token", { method: "POST", body });
    if (!response.ok) throw new Error("Email or password is wrong.");
    const data = (await response.json()) as TokenPair;
    setToken(data.access_token);
    setRefreshToken(data.refresh_token);
    return data;
  },
  me: () => request<User>("/api/auth/me"),
  stores: () => request<Store[]>("/api/stores"),
  runway: () => request<RunwayResponse>(scoped("/api/ai/runway")),
  drugs: (q = "") => request<DrugStock[]>(scoped(`/api/drugs${q ? `?q=${encodeURIComponent(q)}` : ""}`)),
  drug: (id: number) => request<DrugDetail>(scoped(`/api/drugs/${id}`)),
  forecast: (id: number, horizon = 30) =>
    request<ModuleResult<ForecastData>>(scoped(`/api/ai/forecast/${id}?horizon_days=${horizon}`)),
  alerts: () => request<Alert[]>("/api/alerts"),
  acknowledge: (id: number) => request<Alert>(`/api/alerts/${id}/acknowledge`, { method: "POST" }),
  customers: (q = "") => request<Customer[]>(`/api/customers${q ? `?q=${encodeURIComponent(q)}` : ""}`),

  queue: () => request<{ store_id: number; fills: QueuedFill[] }>(scoped("/api/fills/queue")),

  suggestions: () => request<SuggestionResponse>(scoped("/api/purchasing/suggestions")),
  orders: () => request<{ orders: PurchaseOrder[] }>(scoped("/api/purchasing/orders")),
  createOrder: (supplierId: number, lines: OrderLine[], note = "") =>
    request<PurchaseOrder>(scoped("/api/purchasing/orders"), {
      method: "POST",
      body: JSON.stringify({ supplier_id: supplierId, lines, note }),
    }),
  submitOrder: (id: number) =>
    request<PurchaseOrder>(`/api/purchasing/orders/${id}/submit`, { method: "POST" }),
  receiveOrder: (id: number, receipts: Receipt[]) =>
    request<ReceiveResult>(`/api/purchasing/orders/${id}/receive`, {
      method: "POST",
      body: JSON.stringify({ receipts }),
    }),
  cancelOrder: (id: number, reason: string) =>
    request<PurchaseOrder>(`/api/purchasing/orders/${id}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  closeOrderShort: (id: number, reason: string) =>
    request<PurchaseOrder>(`/api/purchasing/orders/${id}/close-short`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  pullFill: (id: number, allowPartial = true) =>
    request<PullResult>(`/api/fills/${id}/pull`, {
      method: "POST",
      body: JSON.stringify({ allow_partial: allowPartial }),
    }),
  verifyFill: (id: number, allowSelfCheck = false) =>
    request<QueuedFill>(`/api/fills/${id}/verify?allow_self_check=${allowSelfCheck}`, { method: "POST" }),
  rejectFill: (id: number, reason: string) =>
    request<QueuedFill>(`/api/fills/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),
  pickupFill: (id: number) => request<QueuedFill>(`/api/fills/${id}/pickup`, { method: "POST" }),
  cancelFill: (id: number, reason: string) =>
    request<{ returned_units: number; status: string }>(`/api/fills/${id}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  owedFill: (id: number) => request<QueuedFill>(`/api/fills/${id}/owed`, { method: "POST" }),
  clinicalCheck: (id: number) => request<ClinicalCheck>(`/api/fills/${id}/clinical`),

  assistantQueries: () =>
    request<{ queries: AssistantQuery[]; planner_available: boolean }>(
      "/api/ai/assistant/queries",
    ),
  ask: (question: string) =>
    request<AssistantResult>(scoped("/api/ai/assistant/ask"), {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
  runAssistantQuery: (name: string, params: Record<string, string | number>) =>
    request<AssistantResult>(scoped("/api/ai/assistant/query"), {
      method: "POST",
      body: JSON.stringify({ name, params }),
    }),
  modules: () => request<ModuleMeta[]>("/api/ai/modules"),
  runNightly: () => request<NightlyResult>(scoped("/api/ai/nightly"), { method: "POST" }),
  transfers: () =>
    request<ModuleResult<{ suggestions: Transfer[] }>>("/api/ai/transfers/run", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  dispense: (payload: { drug_id: number; quantity: number; customer_id?: number }) =>
    request<{ dispense_ids: number[]; lots_used: Lot[]; remaining_on_hand: number }>(
      scoped("/api/stock/dispense"),
      { method: "POST", body: JSON.stringify({ ...payload, store_id: storeId }) },
    ),
};

/** Unauthenticated customer lookups. Deliberately a separate object: nothing here
 *  should ever accidentally inherit a staff token or a store scope. */
export const publicApi = {
  async network(dataMode: DataMode = "rxonhand") {
    const response = await fetch(`/api/public/network?data_mode=${dataMode}`);
    if (!response.ok) throw new Error("Couldn't load the network.");
    return (await response.json()) as NetworkShape;
  },
  async searchDrugs(q: string) {
    const response = await fetch(`/api/public/drugs?q=${encodeURIComponent(q)}`);
    if (!response.ok) throw new Error("Search is unavailable right now.");
    return (await response.json()) as PublicDrug[];
  },
  async availability(
    drugId: number,
    lat: number,
    lon: number,
    radius = 50,
    dataMode: DataMode = "rxonhand",
  ) {
    const response = await fetch(
      `/api/public/availability?drug_id=${drugId}&latitude=${lat}&longitude=${lon}` +
        `&radius_miles=${radius}&data_mode=${dataMode}`,
    );
    if (response.status === 429) throw new Error("Too many lookups. Wait a minute and try again.");
    if (!response.ok) throw new Error("We couldn't check availability just now.");
    return (await response.json()) as AvailabilityResponse;
  },
};

/** Coordinates only, no names: enough to draw the chain, nothing about what
 *  any one counter holds. */
export type NetworkShape = {
  data_mode: DataMode;
  pharmacies: number;
  states: string[];
  medications: number;
  medications_priced: number;
  points: { lat: number; lon: number }[];
};
export type PublicDrug = {
  drug_id: number;
  name: string;
  generic_name: string;
  brand_names: string;
  strength: string;
  form: string;
  prescription_required: boolean;
  controlled: boolean;
};
/** Which half of the demonstration is on screen.
 *
 *  "rxonhand" is an invented chain with invented stock and prices — it names no
 *  real business, so it can show the whole product. "real" is the public data
 *  that actually exists: real pharmacy names, addresses and phones, and the CMS
 *  acquisition cost. It has no availability and no opening hours, because
 *  nobody publishes the first and NPPES doesn't carry the second.
 */
export type DataMode = "rxonhand" | "real";

export type StoreAvailability = {
  store_id: number;
  name: string;
  address: string;
  phone: string | null;
  /** null in real mode: the seeded hours are the same invented string on every
   *  store, which is a fabricated fact once the card carries a real name. */
  hours: string | null;
  distance_miles: number;
  /** Absent in real mode. The per-store price is simulated. */
  price?: number;
  price_basis?: string;
  availability: "in_stock" | "limited" | "out_of_stock" | "call_store" | "unpublished";
  availability_note?: string;
};
export type AcquisitionCost = {
  per_unit: number;
  pricing_unit: string;
  effective: string;
  basis: string;
  source: string;
};
export type AvailabilityResponse = {
  drug: PublicDrug;
  as_of: string;
  data_mode: DataMode;
  searched_radius_miles: number;
  nearest_in_stock: StoreAvailability | null;
  /** Real mode only, and null when CMS publishes no cost for this NDC. */
  acquisition_cost: AcquisitionCost | null;
  /** Real mode: seeded branches withheld because they have no registry
   *  provenance. Without this an empty list reads as "nobody near you has
   *  it" when it means "we have no real pharmacies here". */
  demo_stores_hidden: number;
  stores: StoreAvailability[];
  disclaimer: string;
};
export type Store = {
  id: number;
  name: string;
  city: string;
  state: string;
  latitude: number;
  longitude: number;
};
export type Transfer = {
  drug_name: string;
  from_store: string;
  to_store: string;
  units: number;
  distance_miles: number;
  receiving_days_of_supply: number;
};

export type TokenPair = {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
};
export type User = { id: number; email: string; full_name: string; role: string; store_id: number | null };
export type Lot = { batch_id: number; lot_number: string; units: number };
export type RunwayRow = {
  drug_id: number;
  name: string;
  strength: string;
  controlled_schedule: string | null;
  on_hand: number;
  mean_daily_demand: number;
  days_of_supply: number | null;
  lead_time_days: number;
  order_by_days: number | null;
};
export type RunwayResponse = { as_of: string; drugs: RunwayRow[] };
export type DrugStock = {
  id: number;
  ndc_code: string;
  name: string;
  strength: string;
  form: string;
  controlled_schedule: string | null;
  on_hand: number;
  lots: number;
  earliest_expiry: string | null;
  unit_price: number;
  mean_daily_demand: number | null;
  days_of_supply: number | null;
};
export type Batch = {
  id: number;
  lot_number: string;
  quantity_on_hand: number;
  expiry_date: string;
  unit_cost: number;
  quarantined: boolean;
};
export type DrugDetail = { drug: DrugStock & { generic_name: string }; batches: Batch[]; on_hand: number };
export type ForecastData = {
  drug_name: string;
  on_hand: number;
  history_days: number;
  mean_daily_demand: number;
  reorder_point: number;
  safety_stock: number;
  should_order_now: boolean;
  recommended_order_units: number;
  days_of_supply: number | null;
  projected_stockout_date: string | null;
  forecast: { date: string; units: number }[];
  backtest: {
    status: string;
    model_mae?: number;
    seasonal_naive_mae?: number;
    skill_vs_baseline?: number;
    beats_baseline?: boolean;
    folds?: number;
  };
};
export type ModuleResult<T> = {
  module: string;
  generated_at: string;
  confidence: string;
  notes: string[];
  data: T;
};
export type Alert = {
  id: number;
  kind: string;
  severity: string;
  title: string;
  detail: string;
  drug_id: number | null;
  source_module: string;
  created_at: string;
};
export type Customer = {
  id: number;
  first_name: string;
  last_name: string;
  date_of_birth: string;
  phone: string | null;
  allergies: string | null;
  insurance_provider: string | null;
};
export type FillStatus =
  | "queued"
  | "in_progress"
  | "awaiting_verification"
  | "ready"
  | "picked_up"
  | "on_hold"
  | "cancelled";
export type QueuedFill = {
  id: number;
  customer_id: number;
  drug_id: number;
  prescription_id: number | null;
  drug_name: string | null;
  drug_strength: string | null;
  controlled_schedule: string | null;
  quantity_requested: number;
  quantity_dispensed: number;
  owed: number;
  status: FillStatus;
  hold_reason: string | null;
  note: string;
  created_at: string;
  filled_by: number | null;
  /** clear | conflict | unknown | none_on_file.
   *
   *  "unknown" is not "clear": an allergy the system could not interpret is a
   *  reason to look, not to proceed. "none_on_file" is split out from it
   *  because they are different jobs -- unknown means a pharmacist has to read
   *  text the matcher couldn't, none_on_file means nobody has asked the
   *  patient yet. Most records carry no allergy text, so merging them greys
   *  out most of the queue and the badge stops being read at all. */
  allergy_state: "clear" | "conflict" | "unknown" | "none_on_file";
};
export type ClinicalCheck = {
  confidence: string;
  notes: string[];
  data: {
    interactions_checked: false;
    allergy: {
      conflicts: { drug_name: string; stated_allergy: string; matched_class: string }[];
      unevaluated: string[];
      checked?: string[];
      /** Recognised terms with no pharmacologic class to collide with (latex,
       *  shellfish) and the phrases meaning "asked, none". Shown, not dropped,
       *  so silence is never mistaken for a match. */
      set_aside?: string[];
      on_file?: boolean;
      clear: boolean;
      state?: "clear" | "conflict" | "unknown" | "none_on_file";
    };
    adherence: {
      drug_name: string;
      fills: number;
      proportion_days_covered: number | null;
      adherent: boolean | null;
      reason: string | null;
    }[];
    duplicate_therapy: { drug_names: string[]; shared_classes: string[] }[];
  };
};
export type AssistantParam = {
  name: string;
  type: "integer" | "string";
  required: boolean;
  description: string;
};
export type AssistantQuery = {
  name: string;
  description: string;
  parameters: AssistantParam[];
  touches_patient_data: boolean;
  examples: string[];
};
export type AssistantRun = {
  query: string;
  description: string;
  params: Record<string, string | number>;
  rows: Record<string, unknown>[];
  row_count: number;
  truncated: boolean;
  contains_patient_data: boolean;
  /** False for patient queries. The rows went to the pharmacist and not to the
   *  model, and the UI says so where the rows are, not in a footnote. */
  shown_to_model: boolean;
};
export type AssistantResult = {
  module: string;
  generated_at: string;
  confidence: string;
  notes: string[];
  data: {
    question: string;
    answer: string | null;
    refused: string | null;
    planner_used: boolean;
    queries_run: AssistantRun[];
  };
};
export type PullResult = {
  dispensed: number;
  owed: number;
  status: FillStatus;
  partial?: boolean;
};
export type NightlyResult = {
  expiry_lots_at_risk: number;
  projected_waste_value: number;
  volume_flags: number;
  early_refill_flags: number;
  transfer_suggestions: number;
  reorder_suggestions: number;
  /** `checked: null` with an `error` means the openFDA feed could not be read —
   *  which is not the same as "no recalls", and must not read like it. */
  recalls: { checked: number | null; quarantined?: number; needs_review?: number; error?: string };
};
export type Suggestion = {
  drug_id: number;
  drug_name: string;
  strength: string;
  supplier_id: number | null;
  supplier_name: string;
  on_hand: number;
  reorder_point: number;
  days_of_supply: number | null;
  lead_time_days: number;
  recommended_units: number;
  unit_cost: number;
  estimated_cost: number;
  confidence: string;
  beats_baseline: boolean | null;
  forecast_note: string;
};
export type SuggestionResponse = {
  store_id: number;
  as_of: string;
  estimated_total: number;
  suggestions: Suggestion[];
};
export type OrderLine = {
  drug_id: number;
  quantity: number;
  unit_cost?: number;
  forecast_note?: string;
};
export type PurchaseOrderLineRow = {
  id: number;
  drug_id: number;
  drug_name: string | null;
  strength: string | null;
  quantity_ordered: number;
  quantity_received: number;
  outstanding: number;
  unit_cost: number;
  forecast_note: string;
};
export type PurchaseOrder = {
  id: number;
  supplier_id: number;
  supplier_name: string | null;
  status: "draft" | "submitted" | "partial" | "received" | "cancelled";
  expected_at: string | null;
  submitted_at: string | null;
  created_at: string;
  total_cost: number;
  note: string;
  lines: PurchaseOrderLineRow[];
};
export type Receipt = {
  line_id: number;
  quantity: number;
  lot_number: string;
  expiry_date: string;
  unit_cost?: number;
};
export type ReceiveResult = {
  order_id: number;
  status: string;
  lines_booked: { line_id: number; units: number; lot_number: string }[];
  fills_released: number[];
};
export type ModuleMeta = {
  key: string;
  name: string;
  description: string;
  status: string;
  requires: string[];
};
