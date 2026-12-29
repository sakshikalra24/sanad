export type Role = "owner" | "approver" | "viewer";
export interface User { id: string; email: string; role: Role; company: string }

export interface Contract {
  id: string;
  title: string;
  supplier_name: string;
  supplier_email: string;
  filename: string;
  status: "processing" | "ready" | "failed";
  error: string | null;
  created_at: string;
}
export interface Clause { id: string; ref: string; heading: string; text: string }
export interface ContractDetail extends Contract { clauses: Clause[] }
export interface Answer {
  answered: boolean;
  answer: string;
  citations: { clause_ref: string; quote: string }[];
}

export type InvoiceStatus = "processing" | "needs_review" | "clean" | "resolved" | "failed";
export interface Invoice {
  id: string;
  contract_id: string;
  supplier_name: string;
  filename: string;
  status: InvoiceStatus;
  error: string | null;
  number: string | null;
  invoice_date: string | null;
  currency: string | null;
  total: string | null;
  at_risk: string;
  warning: string | null;
  created_at: string;
}
export interface Line {
  position: number;
  description: string;
  quantity: string;
  unit_price: string;
  amount: string;
  agreed_rate: string | null;
}
export interface Finding {
  id: string;
  line_position: number | null;
  kind: string;
  title: string;
  detail: string;
  amount: string;
  quote: string | null;
  clause_ref: string | null;
  clause_heading: string | null;
  clause_text: string | null;
  status: "open" | "confirmed" | "dismissed";
  decided_by: string | null;
}
export interface InvoiceDetail extends Invoice {
  contract_title: string;
  subtotal: string | null;
  vat: string | null;
  lines: Line[];
  findings: Finding[];
}

export interface Approval {
  id: string;
  trace_id: string;
  agent: string;
  tool: string;
  arguments: { to: string; subject: string; body: string };
  warning: string | null;
  status: "pending" | "approved" | "rejected";
  decided_by: string | null;
  created_at: string;
}
export interface AgentEvent {
  id: string;
  trace_id: string;
  agent: string;
  kind: "model_call" | "embedding" | "scan" | "tool_call" | "approval";
  name: string;
  decision: "allowed" | "blocked" | "flagged" | "pending" | "failed";
  reason: string | null;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: string;
  latency_ms: number | null;
  created_at: string;
}
export interface Usage {
  agent: string;
  spent_today_usd: string;
  daily_budget_usd: string;
  model_calls_today: number;
  blocked_today: number;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

function explain(status: number, detail: unknown): string {
  if (typeof detail === "string") return detail;
  // FastAPI reports invalid fields as a list.
  if (Array.isArray(detail) && detail[0]?.msg) {
    const field = String(detail[0].loc?.at(-1) ?? "").replaceAll("_", " ");
    return `Check the ${field || "form"}: ${detail[0].msg}`;
  }
  return status >= 500 ? "The service is not responding. Try again in a minute." : "That did not work.";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "You appear to be offline. Check your connection and try again.");
  }
  const body: unknown = reply.status === 204 ? undefined : await reply.json().catch(() => undefined);
  if (!reply.ok) throw new ApiError(reply.status, explain(reply.status, (body as { detail?: unknown })?.detail));
  return body as T;
}

const send = <T>(path: string, body: unknown) =>
  request<T>(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
const upload = (path: string, form: FormData) => request<{ id: string }>(path, { method: "POST", body: form });

export const api = {
  me: () => request<User>("/identity/me"),
  login: (body: object) => send<User>("/identity/login", body),
  register: (body: object) => send<User>("/identity/register", body),
  logout: () => request<void>("/identity/logout", { method: "POST" }),

  contracts: () => request<Contract[]>("/review/contracts"),
  contract: (id: string) => request<ContractDetail>(`/review/contracts/${id}`),
  addContract: (form: FormData) => upload("/review/contracts", form),
  ask: (id: string, question: string) => send<Answer>(`/review/contracts/${id}/questions`, { question }),

  invoices: () => request<Invoice[]>("/review/invoices"),
  invoice: (id: string) => request<InvoiceDetail>(`/review/invoices/${id}`),
  addInvoice: (form: FormData) => upload("/review/invoices", form),
  decideFinding: (id: string, status: "confirmed" | "dismissed") =>
    send<InvoiceDetail>(`/review/findings/${id}/decision`, { status }),

  approvals: (trace?: string) =>
    request<Approval[]>(`/gateway/approvals${trace ? `?trace_id=${trace}` : ""}`),
  decideApproval: (id: string, approve: boolean) =>
    send<Approval>(`/gateway/approvals/${id}/decision`, { approve }),
  events: (trace?: string) => request<AgentEvent[]>(`/gateway/events${trace ? `?trace_id=${trace}` : ""}`),
  usage: () => request<Usage[]>("/gateway/usage"),
};
