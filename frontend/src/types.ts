/** API types. Mirrors backend/app/models.py. */

export type LineStatus = "matched" | "uncertain" | "unknown";
export type Level = "normal" | "watch" | "alert";
export type AlertStatus = "open" | "confirmed" | "dismissed";
export type ActionName = "distributor_note" | "officer_note" | "asha_visit_list";
export type Lang = "hi" | "mr" | "en";

export interface Alternative {
  sku_id: string;
  brand: string;
  score: number;
}

export interface OrderLine {
  raw_text: string;
  sku_id: string | null;
  brand: string | null;
  strength: string | null;
  form: string | null;
  molecule: string | null;
  group: string | null;
  qty: number;
  unit: string | null;
  confidence: number;
  status: LineStatus;
  alternatives: Alternative[];
  note?: string | null;
  reason?: string | null;
  /** What the chemist said when EarlyRx asked about this line by voice. */
  chemist_answer?: string | null;
  learned?: boolean;
  /** How this line was decided: catalogue match, runner-up, confidence sum. */
  how?: string[];
}

export interface ParsedOrder {
  message_id: string | null;
  chemist_id: string;
  language: string;
  transcript: string;
  lines: OrderLine[];
  not_available: string[];
  notes: string;
  model: string;
  latency_ms: number;
  cached?: boolean;
  /** How the whole order was decided: reader, guards, fallbacks. */
  decided?: string[];
  /** What the chemist changed after sending (app/followup.py), on the clerk's order. */
  followup?: import("./lib/followup").FollowUpNote | null;
  removed_lines?: { brand?: string | null; raw_text?: string }[];
}

export interface CatalogueItem {
  sku_id: string;
  brand: string;
  strength: string;
  form: string;
  pack: string;
  molecule: string;
  group: string;
  unit: string;
  aliases?: string;
  /** True when the brand matched a listing in the real A-Z Indian medicine dataset; maker and MRP come from it. */
  verified?: boolean;
  manufacturer?: string;
  mrp_inr?: string;
  listed_as?: string;
}

export interface Group {
  id: string;
  label: string;
  label_hi: string;
  color_hint: string;
  is_chronic: boolean;
}

export interface Pincode {
  pin: string;
  area: string;
  ward: string;
  lat: number;
  lng: number;
  population: number;
}

export interface Chemist {
  chemist_id: string;
  shop_name: string;
  owner_first_name: string;
  pin: string;
  lat: number;
  lng: number;
  language: Lang;
  software: string;
}

export interface Distributor {
  name: string;
  area_served?: string;
  chemist_ids: string[];
}

export interface Asha {
  asha_id: string;
  first_name: string;
  pin: string;
  language: Lang;
}

export type MessageType = "voice" | "photo" | "text";
export type MessageStatus = "new" | "parsed" | "approved";

export interface InboxMessage {
  id: string;
  chemist_id: string;
  received_at: string;
  type: MessageType;
  text?: string | null;
  media?: string | null;
  media_url?: string | null;
  status: MessageStatus;
  parsed?: ParsedOrder | null;
  approved_by?: string | null;
  approved_at?: string | null;
  order_id?: string | null;
  chemist?: { shop_name?: string | null; owner_first_name?: string | null; pin?: string | null; language?: string | null } | null;
}

export interface OrderRecord {
  order_id: string;
  chemist_id: string;
  pin: string;
  message_id: string | null;
  lines: OrderLine[];
  approved_by: string;
  created_at: string;
}

export interface SeriesPoint {
  date: string;
  units: number;
  baseline: number;
}

export interface Cell {
  pin: string;
  group: string;
  today: number;
  baseline: number;
  ratio: number;
  z: number;
  breadth: number;
  level: Level;
  series: SeriesPoint[];
  flags?: string[];
}

export interface SignalResponse {
  as_of: string;
  cells: Cell[];
  simulated?: boolean;
  note?: string;
  suppressed?: Suppressed[];
}

export interface Suppressed {
  pin: string;
  group: string;
  ratio: number;
  breadth: number;
  why: string;
}

export interface BlindSpot {
  kind: "silent_chemist" | "not_a_customer" | "silent_asha" | "no_asha";
  id: string;
  name: string;
  pin: string;
  area: string;
  last: string;
  days_quiet: number | null;
  why: string;
}

export interface BlindSpots {
  silent_chemists: BlindSpot[];
  not_customers: BlindSpot[];
  silent_ashas: BlindSpot[];
  no_asha: BlindSpot[];
  summary: string;
  as_of: string;
}

export interface TimeStep {
  key: "detect" | "notify" | "respond";
  label: string;
  target_days: number;
  days: number | null;
  status: "met" | "missed" | "running" | "late" | "waiting";
  start: string;
  end: string;
  started_at: string;
  ended_at: string;
}

export interface Timeliness {
  steps: TimeStep[];
  verdict: "met" | "on_track" | "behind";
}

export interface SeasonContext {
  month: number;
  by_month: number[];
  total: number;
  years: string;
  busy: boolean;
  source: string;
}

export interface EwmaCheck {
  colour: "red" | "yellow" | "blue" | "grey";
  p?: number | null;
  expected?: number | null;
  today: number;
  pin: string;
  method: string;
}

export interface PinDetail {
  pin: string;
  area: string;
  ratio: number;
  breadth: number;
  level: Level;
  today: number;
  ewma?: EwmaCheck | null;
  /** What `ratio` compares: the last `window_days` days (recent_units) against the usual for those days
   * (recent_baseline), which is ratio_raw, divided by chronic_factor. `today` against `baseline_today` is one day. */
  window_days?: number;
  recent_units?: number;
  recent_baseline?: number;
  ratio_raw?: number;
  chronic_factor?: number;
  baseline_today?: number;
}

export interface ReportSummary {
  report_id: string;
  locality_id: string;
  locality: string;
  created_at: string;
  effect: "raised" | "lowered" | "neutral";
  relevant_cases: number;
  households_visited: number;
}

export interface Alert {
  alert_id: string;
  pins: string[];
  group: string;
  level: "watch" | "alert";
  ratio: number;
  breadth: number;
  started: string;
  confidence: number;
  status: AlertStatus;
  asha_reports: number;
  reasons: string[];
  group_label?: string;
  base_confidence?: number;
  pin_details?: PinDetail[];
  reports?: ReportSummary[];
  z?: number;
  ewma?: EwmaCheck | null;
  season?: SeasonContext | null;
  detected?: string;
  timeliness?: Timeliness | null;
  blind_spots?: BlindSpots | null;
}

export interface RadarSku {
  sku_id: string;
  brand: string;
  suggested_qty: number;
  reason: string;
  /** Distributor stock cover (days) when the backend knows it. */
  days_of_cover?: number | null;
}

export interface RadarItem {
  pin: string;
  area: string;
  group: string;
  skus: RadarSku[];
  ratio: number;
  chemists_affected: number;
  level?: Level;
  group_label?: string;
  alert_id?: string | null;
}

export interface LikelyCause {
  cause: string;
  evidence: string;
  confidence: number;
}

export interface Source {
  title: string;
  url: string;
}

export interface VisitItem {
  locality_id: string;
  name: string;
  landmark: string;
  priority: number;
  reason: string;
}

export interface Explanation {
  alert_id?: string;
  summary: string;
  likely_causes: LikelyCause[];
  sources: Source[];
  actions: {
    distributor_note: string;
    officer_note: string;
    asha_visit_list: VisitItem[];
  };
  model: string;
  latency_ms: number;
  grounded?: boolean;
  cached?: boolean;
  search_note?: string;
  search_queries?: string[];
}

export interface ActionApproved {
  approval_id: string;
  alert_id: string;
  action: ActionName;
  approved_by: string;
  created_at: string;
  text: string;
  edited: boolean;
  visit_list?: VisitItem[];
}

export interface AshaVisit extends VisitItem {
  pin?: string;
  alert_id?: string;
  group?: string;
  group_label?: string;
  approved_by?: string;
  approved_at?: string;
  reported?: boolean;
}

export interface AlertUpdate {
  alert_id: string;
  group: string;
  group_label?: string;
  old_confidence: number;
  new_confidence: number;
  old_status?: AlertStatus;
  new_status?: AlertStatus;
  delta?: number;
}

export interface AshaReportResult {
  language: string;
  transcript: string;
  households_visited: number;
  fever: number;
  diarrhoea: number;
  cough: number;
  breathing: number;
  rash: number;
  children_affected: number;
  referred: number;
  water_issue_reported: boolean;
  notes: string;
  /** Count fields said vaguely, hard to hear or that do not add up; shown in amber on the confirm screen. */
  unsure?: string[];
  alert_id: string | null;
  new_confidence: number | null;
  report_id?: string;
  updates?: AlertUpdate[];
  model?: string;
  latency_ms?: number;
}

/** Audit rows as the backend sends them; older field names are accepted too. */
export interface AuditEntry {
  id?: string;
  audit_id?: string;
  ts?: string;
  at?: string;
  actor: string;
  approved_by?: string;
  kind: string;
  ref_id?: string;
  ref?: string;
  summary?: string;
  before?: Record<string, unknown> | null;
  after?: Record<string, unknown> | null;
  detail?: Record<string, unknown>;
}

export interface Metrics {
  orders_parsed: number;
  lines_parsed: number;
  auto_matched_pct: number;
  uncertain_pct: number;
  avg_latency_ms: number;
  asha_reports: number;
  alerts_confirmed: number;
  orders_approved?: number;
  unknown_pct?: number;
  edit_rate_pct?: number;
  latency_p50_ms?: number;
  latency_p95_ms?: number;
  minutes_saved_est?: number;
  reports_confirming?: number;
  reports_cancelling?: number;
  decoys_suppressed?: number;
  alerts_raised?: number;
}

export interface Locality {
  pin: string;
  locality_id: string;
  name: string;
  landmark: string;
}

export interface Health {
  status: string;
  model_fast: string;
  model_reason: string;
  storage: string;
  signal_backend: string;
  offline: boolean;
  /** Who speaks new talk-back lines: "openrouter", "sarvam", "gemini", or "browser" (this device's own voice). */
  speech?: string;
  version?: string;
  demo_day?: string;
}

export interface Telemetry {
  calls: number;
  by_model: Record<string, number>;
  fallbacks: number;
  avg_latency_ms: number;
  errors?: number;
  offline?: boolean;
  grounded_sources_total: number;
  cache_hits: number;
}

// ---------------------------------------------------------------- extended data (mini contract)

export interface Overview {
  orders_30d: number;
  lines_30d: number;
  chemists_active: number;
  share_by_channel: Record<string, number>;
  stockouts_14d: number;
  avg_clerk_minutes_saved_per_order: number;
  avg_clerk_minutes_saved_basis?: string;
  alerts_open: number;
  alerts_confirmed: number;
  simulated: boolean;
}

export interface BacktestEvent {
  event: string;
  area?: string;
  pin: string | number;
  group: string;
  signal_first: string | null;
  asha_rise: string | null;
  official_date: string | null;
  lead_days_vs_official: number | null;
  lead_days_vs_asha: number | null;
  data_status?: string;
}

export interface BacktestNote {
  event?: string;
  pin?: string | number;
  pins?: Array<string | number>;
  group?: string;
  what?: string;
  note?: string;
  why?: string;
  reason?: string;
  summary?: string;
  cause?: string;
  verdict?: string;
  why_missed?: string;
}

export interface Backtest {
  simulated: boolean;
  note: string;
  rule: string;
  events: BacktestEvent[];
  false_alarms: BacktestNote[];
  missed: BacktestNote[];
}

export interface EnvDay {
  date: string;
  temp_max: number | null;
  temp_min: number | null;
  precip_mm: number | null;
  humidity: number | null;
  pm25: number | null;
  pm10: number | null;
  source: string;
}

export interface Stockout {
  sku_id: string;
  brand: string;
  group: string;
  pins: Array<string | number>;
  chemists: number;
  qty_wanted: number;
  days_of_cover?: number | null;
}

export interface AshaDay {
  date: string;
  households_visited: number;
  fever: number;
  diarrhoea: number;
  cough: number;
  referred: number;
  reports: number;
}

/** One line of the order as billed: the read-back the chemist heard and confirmed. */
export interface ReceiptLine {
  sku_id: string;
  name: string;
  qty: number;
}

export interface HeardLine {
  sku_id: string;
  qty: number;
}

export interface ChemistSendResult {
  message_id: string;
  /** "already_sent" when a retry found the first send: nothing was ordered twice. */
  status: "new" | "already_sent" | string;
  receipt?: ReceiptLine[];
}

// ---------------------------------------------------------------- AI usage ledger (GET /api/ai/usage)

export interface AiUsageBucket {
  calls: number;
  prompt_tokens: number;
  output_tokens: number;
  thought_tokens: number;
  cached_tokens: number;
  audio_tokens: number;
  total_tokens: number;
  cost_inr: number;
  avg_prompt_tokens: number;
  avg_output_tokens: number;
  avg_thought_tokens: number;
  avg_total_tokens: number;
  avg_cost_inr: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
}

export interface AiUsage {
  totals: AiUsageBucket & { errors: number; disk_cache_hits: number; labelled_fallbacks: number; requests_seen: number };
  by_job: Record<string, AiUsageBucket>;
  by_model: Record<string, AiUsageBucket>;
  cache: { disk_hit_rate: number; implicit_cached_token_share: number };
  fallback_rate: number;
  error_rate: number;
  latency_ms: { p50: number; p95: number };
  cost_per_order_inr: number;
  budget: { daily_inr: number; spent_today_inr: number; remaining_inr: number; exceeded: boolean };
  assumptions: { usd_inr: number; currency: string };
  limits: {
    rate_limit_per_min_per_ip: number;
    gemini_max_concurrency: number;
    max_upload_mb: number;
    max_text_chars: number;
    image_resolution: string;
    offline: boolean;
  };
  since: string | null;
}

// ---------------------------------------------------------------- voice-first (Wispr Flow build)

export type VoiceAction = "set_qty" | "set_product" | "remove" | "add" | "confirm" | "approve" | "undo" | "read_back" | "none";

export interface VoiceLineRef {
  index: number;
  raw_text: string;
  brand?: string | null;
  sku_id?: string | null;
  qty: number;
}

export interface VoiceCommandRequest {
  text: string;
  lang: Lang;
  lines: VoiceLineRef[];
}

export interface VoiceCommand {
  action: VoiceAction;
  line: number | null;
  qty: number | null;
  sku_id: string | null;
  brand: string | null;
  heard: string;
  reply: string;
  reply_lang: Lang;
  confidence: number;
  source: "rules" | "gemini";
}

export type AskRole = "officer" | "owner" | "clerk" | "chemist" | "asha" | "founder";

export interface AskAnswer {
  intent: "visits" | "stock" | "inbox" | "pin" | "help" | "unknown";
  answer: string;
  answer_lang: Lang;
  facts: string[];
  links: { label: string; href: string }[];
  source: string;
}

export type DataKind = "real" | "derived" | "simulated";

export interface DataFileSource {
  file: string;
  kind: DataKind;
  source: string;
  url: string;
  license: string;
  note: string;
}

export interface DataSources {
  overall: "real" | "mixed" | "simulated";
  label: string;
  files: DataFileSource[];
}

/** Talk-back: one question to the chemist about an unsure line, or the line resolved from their answer. */
export interface ClarifyResult {
  outcome: "ask" | "resolved" | "skipped" | "removed";
  question: string;
  options: Alternative[];
  line: OrderLine | null;
  reply: string;
  reply_lang: string;
}

export interface Clarification {
  raw_text: string;
  sku_id: string | null;
  answer: string;
}

/** A catalogue item mentioned in a salesman's visit note. */
export interface FieldMention {
  sku_id: string;
  brand: string;
  group: string;
  qty: number | null;
  said: string;
}

export interface ShopGuess {
  chemist_id: string;
  shop_name: string;
  area: string;
  pin: string;
  score: number;
}

/** A salesman's spoken visit note, read into structured demand. */
export interface FieldNote {
  text: string;
  chemist_id: string | null;
  shop: ShopGuess | null;
  shop_candidates: ShopGuess[];
  ran_out: FieldMention[];
  asked_for: FieldMention[];
  competitor: string[];
  schemes: string[];
  other_items: FieldMention[];
  summary: string;
  reply_lang: Lang;
  model: string;
}

export interface SavedFieldNote {
  note_id: string;
  stockouts_added: number;
  note: FieldNote;
}

export interface FieldNoteRecord {
  note_id: string;
  at: string;
  salesman: string;
  note: FieldNote;
}

// ---------------------------------------------------------------- 10x: predictive reorder (GET/POST /api/chemist/reorder)

export interface ReorderLine {
  sku_id: string;
  brand: string;
  strength: string;
  unit: string;
  group: string;
  /** What EarlyRx suggests: base_qty from the shop's own ordering plus boost_qty because of an alert nearby. */
  qty: number;
  base_qty: number;
  boost_qty: number;
  per_week: number;
  days_left: number;
  runs_out: string;
  last_ordered: string;
  last_qty: number;
  reason: string;
  boost_reason: string | null;
}

export interface ReorderSuggestion {
  chemist_id: string;
  as_of: string;
  today: string;
  lines: ReorderLine[];
  rising: string[];
  note: string;
}

export interface ReorderSendLine {
  sku_id: string;
  qty: number;
  boost_qty: number;
}

export interface ReorderSendResult {
  message_id: string;
  status: string;
  text: string;
}

// ---------------------------------------------------------------- 10x: split one order across distributors

export interface SplitLine {
  sku_id: string;
  brand: string;
  unit: string;
  qty: number;
  price_rs: number;
  amount_rs: number;
  why: string;
}

export interface SplitPart {
  distributor_id: string;
  name: string;
  short_name: string;
  delivers: string;
  lines: SplitLine[];
  total_rs: number;
  credit_room_rs: number;
  over_credit: boolean;
  simulated: boolean;
}

export interface SplitPlan {
  parts: SplitPart[];
  unfilled: SplitLine[];
  saving_rs: number;
  split: boolean;
  lines_moved_for_stock: number;
  note: string;
}

export interface SplitItem {
  sku_id: string;
  qty: number;
  /** Set only when the chemist's slip held the line, so the distributor's clerk sees it held for the same reason. */
  status?: "uncertain" | "unknown";
  reason?: string;
  raw_text?: string;
}

export interface SplitSent {
  message_id: string | null;
  elsewhere: { order_id: string; distributor: string; lines: number; total_rs: number; delivers: string }[];
  saving_rs: number;
}

/** The government generic for a salt, from the PMBJP Jan Aushadhi list (real). */
export interface JanAushadhi {
  drug_code: string;
  name: string;
  unit_size: string;
  mrp_rs: number;
  /** Its MRP scaled to the catalogue item's pack. */
  per_pack_rs: number | null;
  pack: string;
  match: "exact" | "near";
  note: string;
}

export interface SaltLine {
  sku_id: string;
  brand: string;
  pack: string;
  /** Real MRP for this pack, when the brand is in the A-Z list. */
  brand_mrp_rs: number | null;
  jan_aushadhi: JanAushadhi | null;
}

export interface SwapLine {
  /** The line's place on the chemist's slip. */
  ref: number;
  sku_id: string;
  brand: string;
  qty: number;
  unit: string;
  group: string;
  to_sku_id: string;
  to_brand: string;
  to_group: string;
  /** Packs of the new brand that hold what was asked. Differs from qty when the pack sizes differ. */
  to_qty: number;
  from_price_rs: number | null;
  to_price_rs: number;
  why: string;
}

export interface SwapPlan {
  /** The chemist's usual distributor, by its short name. */
  home: string;
  swaps: SwapLine[];
  salts: SaltLine[];
  note: string;
}

export interface SwapItem {
  ref: number;
  sku_id: string;
  qty: number;
}

// ---------------------------------------------------------------- 10x: expiry on the shelf and drafted returns

export type ExpiryAction = "return" | "wait" | "keep" | "too_late";

export interface ExpiryLot {
  sku_id: string;
  brand: string;
  strength: string;
  unit: string;
  group: string;
  batch_no: string;
  /** YYYY-MM, as printed on the strip. */
  expiry: string;
  expires_on: string;
  days_left: number;
  delivered_on: string;
  left: number;
  sells: number;
  at_risk: number;
  ptr_rs: number;
  value_rs: number;
  dormant: boolean;
  action: ExpiryAction;
  advice: string;
  return_opens: string;
  return_closes: string;
  claimed: number;
}

export interface ReturnTerms {
  distributor: string;
  opens_days_before: number;
  closes_days_after: number;
  min_value_rs: number;
  checklist: string[];
}

export interface ExpiryReport {
  chemist_id: string;
  today: string;
  home: string;
  lots: ExpiryLot[];
  returnable_rs: number;
  terms: ReturnTerms;
  rejected: string;
  note: string;
}

export interface ReturnLotIn {
  sku_id: string;
  batch_no: string;
  qty: number;
}

export interface ReturnLine {
  sku_id: string;
  brand: string;
  batch_no: string;
  expiry: string;
  qty: number;
  unit: string;
  value_rs: number;
}

export interface ReturnClaim {
  claim_id: string;
  chemist_id: string;
  distributor: string;
  lines: ReturnLine[];
  value_rs: number;
  sent_at: string;
  status: "sent";
  note: string;
}

// ---------------------------------------------------------------- 10x: refill reminders for chronic patients

export type RefillStatus = "lapsed" | "due" | "soon" | "ok" | "stopped";

/** A regular BP or diabetes patient as the shop names them. The label stays on this shop's screen. */
export interface RefillPatient {
  patient_id: string;
  label: string;
  sku_id: string;
  brand: string;
  unit: string;
  group: string;
  qty: number;
  every_days: number;
  last_bought: string;
  due_on: string;
  days_to_due: number;
  status: RefillStatus;
  reminded_on: string;
  lang: Lang;
  message: string;
  simulated: boolean;
}

export interface RefillStock {
  sku_id: string;
  brand: string;
  unit: string;
  qty: number;
  patients: number;
  lapsed_qty: number;
}

export interface RefillReport {
  chemist_id: string;
  today: string;
  shop: string;
  patients: RefillPatient[];
  stock: RefillStock[];
  note: string;
  /** Set when this week's refill stock was already ordered today, so the button doesn't offer it twice. */
  stock_ordered_on?: string | null;
}

export type RefillAction = "bought" | "remind" | "stop" | "resume";

export interface RefillVoiceResult {
  action: RefillAction | "add" | "already" | "unclear" | "check";
  patient: RefillPatient | null;
  reply: string;
  report: RefillReport;
}

export interface RefillStockResult extends ReorderSendResult {
  prompted_units: number;
}

// ---------------------------------------------------------------- 10x: the udhaar (credit) book

export type LedgerStatus = "overdue" | "open" | "settled";

export interface LedgerEntry {
  entry_id: string;
  day: string;
  kind: "credit" | "paid";
  amount_rs: number;
  note: string;
  simulated: boolean;
}

/** A regular who buys on credit, as the shop names them. Stays on this shop's screen. */
export interface LedgerCustomer {
  customer_id: string;
  label: string;
  balance_rs: number;
  since: string;
  days_open: number;
  last_paid: string;
  status: LedgerStatus;
  reminded_on: string;
  lang: Lang;
  message: string;
  entries: LedgerEntry[];
  simulated: boolean;
}

export interface LedgerReport {
  chemist_id: string;
  today: string;
  shop: string;
  customers: LedgerCustomer[];
  owed_to_you_rs: number;
  overdue_rs: number;
  owed_by_you_rs: number;
  distributors: { name: string; owed_rs: number }[];
  note: string;
}

export interface LedgerVoiceResult {
  action: "credit" | "paid" | "balance" | "remind" | "unclear" | "check";
  customer: LedgerCustomer | null;
  reply: string;
  report: LedgerReport;
}
