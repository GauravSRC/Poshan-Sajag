// Thin fetch client for /api/v1. The session (JWT + user) lives in localStorage; identity data cached
// offline is encrypted separately (lib/offline/crypto.ts).
import type {
  AskResult, AsrResult, BlockDashboard, ChildCard, DemoUsers, Flag, Followups, LinkageQueue, LoginResult,
  MeasurementResult, ParsedNumber, ChaosState, Integrity, ProviderRow, SpotList, SectorDashboard, SyncResult, TodayList, User, VoiceStatus, EscalationView,
} from "./types";

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";
export const API = `${BASE}/api/v1`;
const SESSION_KEY = "ps.session";

export interface Session { token: string; user: User; expires: number }

export function getSession(): Session | null {
  try {
    const s = JSON.parse(localStorage.getItem(SESSION_KEY) ?? "null") as Session | null;
    return s && s.expires > Date.now() ? s : null;
  } catch {
    return null;
  }
}
export function setSession(s: Session | null): void {
  if (s) localStorage.setItem(SESSION_KEY, JSON.stringify(s));
  else localStorage.removeItem(SESSION_KEY);
  window.dispatchEvent(new Event("ps-session"));
}

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : `HTTP ${status}`);
  }
}
export const isOfflineError = (e: unknown): boolean => e instanceof TypeError || (e instanceof ApiError && e.status === 0);

async function req<T>(path: string, init: RequestInit & { purpose?: string } = {}): Promise<T> {
  const s = getSession();
  const headers = new Headers(init.headers);
  if (s) headers.set("Authorization", `Bearer ${s.token}`);
  if (init.body && !(init.body instanceof Blob) && !headers.has("content-type")) headers.set("content-type", "application/json");
  if (init.purpose) headers.set("X-Purpose", init.purpose);
  const r = await fetch(path.startsWith("http") || path.startsWith("/health") ? path : `${API}${path}`, { ...init, headers });
  if (r.status === 401 && s) setSession(null);
  if (!r.ok) {
    let detail: unknown = r.statusText;
    try { detail = ((await r.json()) as { detail?: unknown }).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(r.status, detail);
  }
  const ct = r.headers.get("content-type") ?? "";
  return (ct.includes("application/json") ? r.json() : r.blob()) as Promise<T>;
}
const post = <T>(path: string, body?: unknown, init: RequestInit & { purpose?: string } = {}) =>
  req<T>(path, { ...init, method: "POST", body: body === undefined ? undefined : body instanceof Blob ? body : JSON.stringify(body) });

export const api = {
  health: () => req<{ status: string; version: string }>(`${BASE}/health`),
  ready: () => req<{ ready: boolean; model_version?: string; seeded_at?: string }>("/ready"),
  demoUsers: () => req<DemoUsers>("/auth/demo-users"),
  login: (user_id: string, pin: string) => post<LoginResult>("/auth/demo-login", { user_id, pin }),
  me: () => req<User>("/me"),
  today: (awc: string) => req<TodayList>(`/awc/${awc}/today`),
  roster: (awc: string) => req<{ children: { child: TodayList["items"][0]["child"]; tier: TodayList["items"][0]["tier"]; latest: unknown }[] }>(`/awc/${awc}/children`),
  child: (id: string, purpose = "care follow-up") => req<ChildCard>(`/children/${id}`, { purpose }),
  measure: (id: string, body: Record<string, unknown>) => post<MeasurementResult>(`/children/${id}/measurements`, body),
  confirm: (mid: string) => post<MeasurementResult>(`/measurements/${mid}/confirm`, {}),
  correct: (mid: string, body: Record<string, unknown>) => post<MeasurementResult>(`/measurements/${mid}/correct`, body),
  complete: (actionId: number, body: Record<string, unknown>) => post<Record<string, unknown>>(`/actions/${actionId}/complete`, body),
  followups: () => req<Followups>("/followups"),
  sync: (mutations: unknown[]) => post<SyncResult>("/sync", { mutations }),
  sector: (id: string) => req<SectorDashboard>(`/sectors/${id}/dashboard`),
  block: (id: string) => req<BlockDashboard>(`/blocks/${id}/dashboard`),
  escalations: (all = false) => req<{ escalations: EscalationView[] }>(`/escalations${all ? "?include_resolved=true" : ""}`),
  ack: (id: number, note?: string) => post<EscalationView>(`/escalations/${id}/ack`, { note }),
  resolve: (id: number, note?: string) => post<EscalationView>(`/escalations/${id}/resolve`, { note }),
  capacity: (awc: string, capacity: number) => req<{ awc: string; capacity: number }>(`/awc/${awc}/capacity`, { method: "PUT", body: JSON.stringify({ capacity }) }),
  linkage: () => req<LinkageQueue>("/linkage/review"),
  decide: (cardId: string, decision: "same" | "different" | "skip") => post<Record<string, unknown>>(`/linkage/pairs/${cardId}/decision`, { decision }),
  handoffs: () => req<{ handoffs: Record<string, unknown>[] }>("/handoffs"),
  flags: () => req<{ flags: Flag[] }>("/flags"),
  setFlags: (body: Partial<Record<string, boolean>>) => req<{ flags: Flag[] }>("/admin/flags", { method: "PUT", body: JSON.stringify(body) }),
  demoReset: () => post<{ reset: boolean }>("/admin/demo-reset"),
  audit: (q = "") => req<{ rows: Record<string, unknown>[] }>(`/audit${q}`),
  integrity: () => req<Integrity>("/integrity"),
  reviewFlag: (awc: string, code: string, status: string, note?: string) => post<unknown>(`/integrity/flags/${awc}/${code}`, { status, note }),
  spotList: (awc: string) => req<SpotList>(`/integrity/spot-check/${awc}`),
  spotRecord: (childId: string, weight_kg: number) => post<unknown>(`/integrity/spot-check/${childId}`, { weight_kg }),
  verifyAudit: () => req<{ valid: boolean; checked: number; first_bad_id: number | null }>("/audit/verify"),
  chaos: () => req<ChaosState>("/admin/chaos"),
  setChaos: (key: string, value: boolean) => req<ChaosState>("/admin/chaos", { method: "PUT", body: JSON.stringify({ key, value }) }),
  providers: () => req<{ providers: ProviderRow[] }>("/providers/status"),
  voiceStatus: () => req<VoiceStatus>("/voice/status"),
  asr: (wav: Uint8Array, field?: string, signal?: AbortSignal) =>
    post<AsrResult>(`/voice/asr${field ? `?field=${field}` : ""}`, new Blob([wav as BlobPart], { type: "audio/wav" }),
      { headers: { "content-type": "audio/wav" }, signal }),
  parse: (text: string, field: string) => post<{ parsed: ParsedNumber }>("/voice/parse", { text, field }),
  tts: (text: string, signal?: AbortSignal) => post<Blob | { use_browser: boolean }>("/voice/tts", { text }, { signal }),
  ask: (body: { question: string; kind: "why" | "what" | "free"; child_id?: string; note?: string }, signal?: AbortSignal) =>
    post<AskResult>("/assistant/ask", body, { signal }),
  consent: (notice_version: string) => post<{ recorded: boolean }>("/consent", { notice_version }),
  metrics: () => req<Record<string, unknown>>("/metrics"),
  evidence: <T = Record<string, unknown>>(path: string) => req<T>(`/${path}`),
};
