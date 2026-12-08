// Response shapes of the Poshan Sajag API (only the fields the app uses).

export type Role = "aww" | "supervisor" | "cdpo" | "anm" | "admin";
export type TierId = "sam" | "u6" | "check" | "mam" | "rising" | "watch" | "ok";

export interface User {
  id: string; name: string; name_hi: string; role: Role; role_hi: string; role_en: string;
  awc: string | null; sector: string | null; block: string; featured?: boolean; village?: string; village_hi?: string;
  awcs?: string[];
}
export interface DemoUsers { banner: { hi: string; en: string }; pin_hint: string; users: User[] }
export interface LoginResult { access_token: string; expires_in: number; user: User }

export interface ChildRef { id: string; name_hi: string; name_en: string; sex?: "M" | "F"; awc: string; age_months?: number }
export interface Tier { tier: TierId; tier_hi: string; tier_en: string; color: string; icon: string }
export interface Reason { code: string; group: string; hi: string; en: string; sources: string[]; weight: number }

export interface ActionView {
  id: number; rule_id: string; class: string; text_hi: string; text_en: string; with: string | null; due: string;
  overdue_days: number; due_today: boolean; status: string; misses: number; last_reason: string | null;
  ai_driven: boolean; created_at: string; sources: string[];
  queued: { rule_id: string; text_hi: string; text_en: string }[];
  history: { at: string; event: string; by: string; rule?: string; reason?: string }[];
}

export interface TodayItem {
  rank: number; class: string; child: ChildRef; tier: Tier; risk_word: string | null; risk_word_hi: string | null;
  risk: number | null; reason: Reason | null; action: ActionView | null;
}
export interface TodayList {
  synthetic: boolean; awc: string; village: string; village_hi: string; date: string; capacity: number;
  items: TodayItem[]; more: number; more_ids: string[]; ai_ranking: boolean; banner: { hi: string; en: string } | null;
  model_version: string | null;
}

export interface Latest {
  date: string; weight_kg: number | null; height_cm: number | null; muac_mm: number | null; oedema: boolean;
  whz: number | null; waz: number | null; haz: number | null; dq: string;
}
export interface Assessment {
  child_id: string; as_of: string; tier: TierId; tier_hi: string; tier_en: string; color: string; icon: string;
  status: string | null; safety_codes: string[]; risk_word: string | null; risk_word_hi: string | null;
  abstain: { hi: string; en: string } | string | null; review: boolean; attention: string[]; reasons: Reason[];
  signals: Record<string, unknown>; latest: Latest | null; model_version: string | null; ai_used: boolean;
  risk?: number | null; groups?: Record<string, number>; drivers?: Record<string, number>;
}
export interface GrowthPoint {
  date: string; weight_kg: number | null; height_cm: number | null; muac_mm: number | null;
  whz: number | null; waz: number | null; haz: number | null; dq: string;
}
export interface TimelineEntry { date: string; at?: string; kind: string; source: string; rule_id?: string | null; reason?: string | null; [k: string]: unknown }
export interface EscalationView {
  id: number; kind: string; label_hi: string; label_en: string; child_id: string; awc: string; sector: string;
  to_roles: string[]; status: "open" | "ack" | "resolved"; created_at: string; age_hours: number;
  detail: Record<string, unknown>; ack_by: string | null; resolved_by: string | null; note: string | null;
  name_hi?: string; name_en?: string;
}
export interface ChildCard {
  synthetic: boolean;
  child: ChildRef & {
    dob: string; mother: string | null; father: string | null; father_hi: string | null; surname: string | null;
    village: string | null; village_hi: string | null; household: Record<string, unknown>;
    sources: { system: string; label: string; ids: string[] }[]; lbw: boolean | null; birth_weight: number | null;
  };
  assessment: Assessment; action: ActionView | null; routine: { text_hi: string; text_en: string } | null;
  growth: GrowthPoint[]; pending_readings: { id: string; date: string; weight_kg: number | null; status: string; codes: string[] }[];
  escalations: EscalationView[]; handoffs: { id: number; kind: string; status: string; created_at: string }[];
  timeline: TimelineEntry[]; ai_ranking: boolean;
}

export interface DQIssue { code: string; severity: string; message_hi: string; message_en: string; params: Record<string, unknown> }
export interface MeasurementResult {
  idempotent_replay: boolean;
  measurement: { id: string; client_id: string; date: string; weight_kg: number | null; status: string; codes: string[]; confirmed: boolean };
  dq: { status: "ok" | "warn" | "block"; issues: DQIssue[]; would_be_sam: boolean; confirm_today: boolean; suggested: Record<string, number> | null } | null;
  assessment: Assessment; action: ActionView | null; routine: unknown;
}

export interface FollowupRow { child: ChildRef; action: ActionView }
export interface Followups { date: string; overdue: FollowupRow[]; today: FollowupRow[]; upcoming: FollowupRow[]; counts: Record<string, number> }

export interface CentreRow {
  awc: string; village: string; village_hi: string; sector: string; lat: number; lon: number; capacity: number;
  children: number; tiers: Record<TierId, number>; open_sam: number; overdue: number; due_today: number;
  dq_score: number | null; heaping_share: number | null; heaping_flag: boolean; escalations_open: number;
  link_reviews: number; flags: { code: string; hi: string; en: string }[];
}
export interface SectorDashboard {
  synthetic: boolean; sector: string; date: string; ai_ranking: boolean; centres: CentreRow[];
  totals: { children: number; open_sam: number; overdue: number; due_today: number; escalations_open: number;
    link_reviews: number; tiers: Record<TierId, number>; dq_score_mean: number };
  escalations: EscalationView[]; handoffs_pending: number;
}
export interface BlockDashboard {
  synthetic: boolean; block: string; date: string; ai_ranking: boolean; kpis: Record<string, number>;
  report_card: { week_start: string; measurements: number; actions_raised: number; actions_done: number; [k: string]: number | string }[];
  sectors: (SectorDashboard["totals"] & { sector: string; centres: number })[];
  centres: CentreRow[];
  equity: { sex: EquityRow[]; social_group: EquityRow[]; note: string };
  note: string;
}
export interface EquityRow { group: string; children: number; flagged_pct: number; sam_mam_pct: number; [k: string]: number | string }

export interface LinkSide { awc: string | null; dob: string | null; given_norm: string | null; mother_norm: string | null; father_norm: string | null; sex: string | null; source_label: string; src_id: string }
export interface LinkCard {
  card_id: string; probability: number; question_hi: string; question_en: string; awc: string;
  left: LinkSide; right: LinkSide; left_child: string; right_child: string; agreements: Record<string, string>;
}
export interface LinkageQueue { pending: LinkCard[]; decided: (LinkCard & { decision: string; by: string })[] }

export interface Flag { key: string; value: boolean; hi: string; en: string }
export interface VoiceStatus {
  asr_order: { name: string; configured: boolean; client_side: boolean }[];
  tts_order: { name: string; configured: boolean; client_side: boolean }[];
  llm: { name: string; configured: boolean };
  last: Record<string, { provider: string; ok: boolean; ms: number; fallback_used: boolean } | null>;
}
export interface ParsedNumber {
  ok: boolean; field: string | null; value: number | null; unit: string | null;
  reason: string | null; readback_hi: string | null; source: "parser" | "llm"; confirm: boolean;
}
export interface AsrResult { text: string | null; provider: string | null; use_browser: boolean; parsed: ParsedNumber | null; fallbacks: unknown[]; reason?: string | null }
export interface AskResult {
  answer_hi: string; citations: { id: string; title: string; source: string; url: string }[]; escalate: boolean;
  refused: boolean; intent: string; provider: string; ai_generated: boolean; fallback_used: boolean;
  fallback_reason: string | null; disclaimer_hi: string;
}
export interface SyncResult {
  results: { client_id: string; ok: boolean; replay?: boolean; status?: number; error?: unknown; result?: unknown }[];
  today: TodayList | null; server_time: string;
}

export interface IntegrityFlag {
  key: string; awc: string; code: string; severity: "high" | "review"; status: string;
  title_hi: string; title_en: string; detail_hi: string; detail_en: string;
  evidence: Record<string, unknown>[];
  history: { status: string; note: string | null; by: string; at: string }[];
}
export interface Integrity { checked: { hi: string; en: string }; flags: IntegrityFlag[]; peers: Record<string, unknown>; high: number }
export interface SpotList {
  agreement: number | null; compared: number; tolerance_kg: number;
  children: { child_id: string; done: boolean; supervisor_kg: number | null; worker_kg: number | null }[];
}
export interface ChaosState { toggles: { key: string; value: boolean; hi: string; en: string }[] }
export interface ProviderRow {
  name: string; kind: string; configured: boolean; verified_docs: string | null; circuit: string;
  calls_today: number; est_cost_today_inr: number; priced: boolean;
}
