import type {
  Locality,
  ActionApproved,
  ActionName,
  AiUsage,
  Alert,
  Asha,
  AshaDay,
  Backtest,
  ChemistSendResult,
  HeardLine,
  ReorderSendLine,
  ReorderSendResult,
  ReorderSuggestion,
  LedgerReport,
  LedgerVoiceResult,
  RefillAction,
  RefillReport,
  RefillStockResult,
  RefillVoiceResult,
  ReturnClaim,
  ReturnLotIn,
  SplitItem,
  SplitPlan,
  SplitSent,
  SwapItem,
  SwapPlan,
  EnvDay,
  Overview,
  Stockout,
  AshaReportResult,
  AshaVisit,
  AuditEntry,
  CatalogueItem,
  Chemist,
  Distributor,
  Explanation,
  ExpiryReport,
  Group,
  Health,
  InboxMessage,
  Metrics,
  OrderLine,
  OrderRecord,
  ParsedOrder,
  Pincode,
  RadarItem,
  SignalResponse,
  Telemetry,
  VisitItem,
  AskAnswer,
  DataSources,
  AskRole,
  Lang,
  VoiceCommand,
  VoiceCommandRequest,
  Alternative,
  Clarification,
  ClarifyResult,
  FieldNote,
  FieldNoteRecord,
  SavedFieldNote,
} from "./types";

const BASE = "/api";

/** An error from the API (or from reaching it), with a plain-English message. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, message: string, detail = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function messageFromBody(body: unknown): string {
  if (typeof body === "string") return body;
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    if (typeof b.message === "string") return b.message;
    if (typeof b.detail === "string") return b.detail;
    if (b.error && typeof b.error === "object") {
      const e = b.error as Record<string, unknown>;
      if (typeof e.message === "string") return e.message;
    }
    if (Array.isArray(b.detail)) {
      return b.detail.map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : String(d))).join("; ");
    }
  }
  return "";
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  let text: string;
  try {
    res = await fetch(`${BASE}${path}`, init);
    text = await res.text();
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "We could not reach the server.", err instanceof Error ? err.message : String(err));
  }
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!res.ok) {
    const detail = messageFromBody(body) || res.statusText;
    const friendly =
      res.status === 404
        ? "We could not find that."
        : res.status >= 500
          ? "The server had a problem. Please try again."
          : detail || "That request was not accepted.";
    throw new ApiError(res.status, friendly, `${res.status} ${detail}`.trim());
  }
  if (!body || typeof body !== "object") {
    throw new ApiError(res.status, "The server sent something we did not expect.", text.slice(0, 200));
  }
  return body as T;
}

function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { signal });
}

function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
}

function postForm<T>(path: string, form: FormData, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { method: "POST", body: form, signal });
}

export interface ParseInput {
  chemistId: string;
  messageId?: string | null;
  file?: Blob | null;
  fileName?: string;
  text?: string;
}

export interface OrderPayload {
  chemist_id: string;
  message_id: string | null;
  lines: OrderLine[];
  approved_by: string;
  /** Lines exactly as the AI read them, so the log can show every edit. */
  original_lines?: OrderLine[];
}

export interface ReportInput {
  ashaId: string;
  localityId: string;
  file?: Blob | null;
  fileName?: string;
  text?: string;
  /** report_id of her earlier report for the same visit: the correction replaces it rather than counting twice. */
  replaces?: string;
}

export const api = {
  health: (signal?: AbortSignal) => get<Health>("/health", signal),
  demoReset: () => postJson<{ status: string }>("/demo/reset", {}),
  telemetry: (signal?: AbortSignal) => get<Telemetry>("/telemetry", signal),
  aiUsage: (signal?: AbortSignal) => get<AiUsage>("/ai/usage", signal),
  dataSources: (signal?: AbortSignal) => get<DataSources>("/data/sources", signal),
  catalogue: (signal?: AbortSignal) => get<CatalogueItem[]>("/catalogue", signal),
  groups: (signal?: AbortSignal) => get<Group[]>("/groups", signal),
  pincodes: (signal?: AbortSignal) => get<Pincode[]>("/pincodes", signal),
  chemists: (signal?: AbortSignal) => get<Chemist[]>("/chemists", signal),
  distributor: (signal?: AbortSignal) => get<Distributor>("/distributor", signal),
  ashas: (signal?: AbortSignal) => get<Asha[]>("/asha", signal),
  inbox: (signal?: AbortSignal) => get<InboxMessage[]>("/inbox", signal),
  metrics: (signal?: AbortSignal) => get<Metrics>("/metrics", signal),
  orders: (signal?: AbortSignal) => get<OrderRecord[]>("/orders?limit=200", signal),
  audit: (signal?: AbortSignal) => get<AuditEntry[]>("/audit", signal),
  signal: (days = 30, signal?: AbortSignal) => get<SignalResponse>(`/signal?days=${days}`, signal),
  alerts: (signal?: AbortSignal) => get<Alert[]>("/alerts", signal),
  alert: (id: string, signal?: AbortSignal) => get<Alert>(`/alerts/${encodeURIComponent(id)}`, signal),
  counted: (alertId: string, signal?: AbortSignal) => get<import("./lib/counted").Counted>(`/counted/${encodeURIComponent(alertId)}`, signal),
  radar: (signal?: AbortSignal) => get<RadarItem[]>("/radar", signal),
  localities: (pin: string, signal?: AbortSignal) => get<Locality[]>(`/localities?pin=${encodeURIComponent(pin)}`, signal),
  ashaVisits: (ashaId: string, signal?: AbortSignal) => get<AshaVisit[]>(`/asha/visits?asha_id=${encodeURIComponent(ashaId)}`, signal),

  overview: (signal?: AbortSignal) => get<Overview>("/overview", signal),
  backtest: (alertId?: string, signal?: AbortSignal) =>
    get<Backtest>(alertId ? `/backtest?alert_id=${encodeURIComponent(alertId)}` : "/backtest", signal),
  environment: (pin: string, days = 30, signal?: AbortSignal) => get<EnvDay[]>(`/environment?pin=${encodeURIComponent(pin)}&days=${days}`, signal),
  stockouts: (days = 14, signal?: AbortSignal) => get<Stockout[]>(`/stockouts?days=${days}`, signal),
  ashaHistory: (pin: string, days = 30, signal?: AbortSignal) => get<AshaDay[]>(`/asha/history?pin=${encodeURIComponent(pin)}&days=${days}`, signal),

  /** A chemist sends an order to the distributor (voice note, photo or text). */
  async chemistSend(
    input: {
      chemistId: string;
      file?: Blob | null;
      fileName?: string;
      text?: string;
      clarifications?: Clarification[];
      /** The phone's id for this send; a retry sends it again and gets the first receipt back. */
      sendKey?: string;
      /** The read-back the chemist confirmed: the only order that is billed. */
      heard?: HeardLine[];
    },
    signal?: AbortSignal,
  ): Promise<ChemistSendResult> {
    const form = new FormData();
    form.append("chemist_id", input.chemistId);
    if (input.file) form.append("file", input.file, input.fileName ?? "upload");
    if (input.text) form.append("text", input.text);
    if (input.clarifications?.length) form.append("clarifications", JSON.stringify(input.clarifications));
    if (input.sendKey) form.append("send_key", input.sendKey);
    if (input.heard?.length) form.append("heard", JSON.stringify(input.heard));
    const receipt = await postForm<ChemistSendResult>("/chemist/send", form, signal);
    if (typeof receipt.message_id !== "string" || !receipt.message_id.trim()) {
      throw new ApiError(200, "The server did not return a delivery receipt.");
    }
    return receipt;
  },

  /** Batches on the shop's shelf that won't sell before they expire, and what to do about each. */
  expiry: (chemistId: string, signal?: AbortSignal) => get<ExpiryReport>(`/chemist/expiry?chemist_id=${encodeURIComponent(chemistId)}`, signal),
  /** Send a checked expiry return to the usual distributor. */
  sendReturn: (chemistId: string, lots: ReturnLotIn[], photosConfirmed: boolean, signal?: AbortSignal) =>
    postJson<ReturnClaim>("/chemist/returns", { chemist_id: chemistId, lots, photos_confirmed: photosConfirmed }, signal),
  /** The shop's regular BP and diabetes patients, who is due a refill, and the reminder drafted for each. */
  refills: (chemistId: string, signal?: AbortSignal) => get<RefillReport>(`/chemist/refills?chemist_id=${encodeURIComponent(chemistId)}`, signal),
  refillAct: (chemistId: string, patientId: string, action: RefillAction, signal?: AbortSignal) =>
    postJson<RefillReport>("/chemist/refills", { chemist_id: chemistId, patient_id: patientId, action }, signal),
  /** A spoken or typed line: add a patient, mark one bought, remind or stop. */
  /** check: read a new patient back without saving ("check" comes back); the shop's yes sends it again without. */
  refillVoice: (chemistId: string, text: string, check = false, signal?: AbortSignal) =>
    postJson<RefillVoiceResult>("/chemist/refills/voice", { chemist_id: chemistId, text, check }, signal),
  /** Order the stock this week's refills need from the usual distributor. */
  sendRefillStock: (chemistId: string, signal?: AbortSignal) =>
    postJson<RefillStockResult>("/chemist/refills/stock", { chemist_id: chemistId }, signal),
  /** The shop's udhaar book: who owes what and since when, against what the shop owes its distributors. */
  ledger: (chemistId: string, signal?: AbortSignal) => get<LedgerReport>(`/chemist/ledger?chemist_id=${encodeURIComponent(chemistId)}`, signal),
  /** A spoken or typed line: credit given, money paid back, a balance, or a settle-up note. */
  ledgerVoice: (chemistId: string, text: string, check = false, signal?: AbortSignal) =>
    postJson<LedgerVoiceResult>("/chemist/ledger/voice", { chemist_id: chemistId, text, check }, signal),
  ledgerRemind: (chemistId: string, customerId: string, signal?: AbortSignal) =>
    postJson<LedgerReport>("/chemist/ledger/remind", { chemist_id: chemistId, customer_id: customerId }, signal),
  /** What the shop is due to reorder, from its own ordering and the alerts around it. */
  reorder: (chemistId: string, signal?: AbortSignal) =>
    get<ReorderSuggestion>(`/chemist/reorder?chemist_id=${encodeURIComponent(chemistId)}`, signal),
  sendReorder: (chemistId: string, lines: ReorderSendLine[], signal?: AbortSignal) =>
    postJson<ReorderSendResult>("/chemist/reorder", { chemist_id: chemistId, lines }, signal),

  /** Where each line would go across the chemist's distributors (the others are simulated). */
  splitPlan: (chemistId: string, lines: SplitItem[], signal?: AbortSignal) =>
    postJson<SplitPlan>("/chemist/split/plan", { chemist_id: chemistId, lines }, signal),
  async sendSplit(chemistId: string, lines: SplitItem[], text: string, unmatched: { raw_text: string; qty: number }[], sendKey: string, signal?: AbortSignal) {
    const receipt = await postJson<SplitSent>("/chemist/split/send", { chemist_id: chemistId, lines, text, unmatched, send_key: sendKey }, signal);
    const home = typeof receipt.message_id === "string" && receipt.message_id.trim();
    if (!Array.isArray(receipt.elsewhere) || (!home && !receipt.elsewhere.length)
        || receipt.elsewhere.some((part) => !part?.order_id || !part.distributor)) {
      throw new ApiError(200, "The server did not return a split receipt.");
    }
    return receipt;
  },
  swapPlan: (chemistId: string, lines: SwapItem[], signal?: AbortSignal) =>
    postJson<SwapPlan>("/chemist/swap/plan", { chemist_id: chemistId, lines }, signal),

  parseOrder(input: ParseInput, signal?: AbortSignal): Promise<ParsedOrder> {
    const form = new FormData();
    form.append("chemist_id", input.chemistId);
    if (input.messageId) form.append("message_id", input.messageId);
    if (input.file) form.append("file", input.file, input.fileName ?? "upload");
    if (input.text) form.append("text", input.text);
    return postForm<ParsedOrder>("/orders/parse", form, signal);
  },

  saveOrder: (payload: OrderPayload) => postJson<{ order_id: string }>("/orders", payload),
  /** Where to download an approved order as a CSV file for the billing software (an export, not a link to it). */
  orderExportUrl: (orderId: string) => `${BASE}/orders/${encodeURIComponent(orderId)}/export.csv`,

  explain: (alertId: string, refresh = false, signal?: AbortSignal) =>
    postJson<Explanation>("/agent/explain", { alert_id: alertId, refresh }, signal),

  approveAction: (body: {
    alert_id: string;
    action: ActionName;
    approved_by: string;
    edited_text?: string;
    /** The visit list in the order the officer left it. */
    visit_list?: VisitItem[];
  }) => postJson<ActionApproved>("/actions/approve", body),

  ashaReport(input: ReportInput, signal?: AbortSignal): Promise<AshaReportResult> {
    const form = new FormData();
    form.append("asha_id", input.ashaId);
    form.append("locality_id", input.localityId);
    if (input.file) form.append("file", input.file, input.fileName ?? "report.webm");
    if (input.text) form.append("text", input.text);
    if (input.replaces) form.append("replaces", input.replaces);
    return postForm<AshaReportResult>("/asha/report", form, signal);
  },

  voiceCommand: (body: VoiceCommandRequest, signal?: AbortSignal) => postJson<VoiceCommand>("/voice/command", body, signal),

  voicePreview: (body: { chemist_id: string; text: string }, signal?: AbortSignal) => postJson<ParsedOrder>("/voice/preview", body, signal),
  voiceClarify: (body: { line: OrderLine; lang: Lang; answer?: string; options?: Alternative[] }, signal?: AbortSignal) =>
    postJson<ClarifyResult>("/voice/clarify", body, signal),
  fieldRead: (body: { text: string; lang: Lang; chemist_id?: string | null }, signal?: AbortSignal) =>
    postJson<FieldNote>("/field/read", body, signal),
  fieldSave: (body: { text: string; lang: Lang; chemist_id?: string | null; salesman: string }) => postJson<SavedFieldNote>("/field/notes", body),
  fieldNotes: (signal?: AbortSignal) => get<FieldNoteRecord[]>("/field/notes", signal),
  voiceAsk: (body: { text: string; lang: Lang; role: AskRole }, signal?: AbortSignal) => postJson<AskAnswer>("/voice/ask", body, signal),

  transcribe(blob: Blob, fileName: string, signal?: AbortSignal): Promise<{ transcript: string; language: Lang }> {
    const form = new FormData();
    form.append("file", blob, fileName);
    return postForm<{ transcript: string; language: Lang }>("/voice/transcribe", form, signal);
  },

  /** Where to fetch the sample media for an inbox message. */
  mediaUrl(message: InboxMessage): string | null {
    if (message.media_url) return message.media_url;
    return message.media ? `${BASE}/inbox/${encodeURIComponent(message.id)}/media` : null;
  },
};
