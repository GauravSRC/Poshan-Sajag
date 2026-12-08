// On-device growth checks, mirroring the API exactly (parity-tested against Python fixtures):
// - WHO 2006 z-scores via @flame-cai/anthro (day-indexed tables, restricted LMS with SD23)
// - the data-quality guard (backend/poshan/dq/guard.py)
// - the WHO 2023 safety rules from the shared rules.json (backend/poshan/risk/rules.py)
// These run offline, instantly, after every reading. The server stays authoritative for risk.
import { createAnthro, type AnthroInstance, type WHOTables } from "@flame-cai/anthro";
import rulesJson from "../rules/rules.json";
import messagesJson from "./dq_messages.json";

export type Sex = "M" | "F";
const NAMES = ["wfa", "lhfa", "bmi", "acfa", "wfl", "wfh"] as const;
const DAYS_PER_MONTH = 30.4375;
const FLAG_LIMITS: Record<string, [number, number]> = { whz: [-5, 5], haz: [-6, 6], waz: [-6, 5], muacz: [-5, 5] };

let instance: AnthroInstance | null = null;
let loading: Promise<AnthroInstance> | null = null;

export type TableLoader = (file: string) => Promise<unknown>;
const fetchLoader: TableLoader = async (file) => {
  const r = await fetch(`/who/${file}`);
  if (!r.ok) throw new Error(`WHO table ${file}: ${r.status}`);
  return r.json();
};

/** Load the WHO tables once (they are precached by the service worker, so this works offline). */
export function loadAnthro(loader: TableLoader = fetchLoader): Promise<AnthroInstance> {
  if (instance) return Promise.resolve(instance);
  loading ??= (async () => {
    const load = async (mode: string) =>
      Object.fromEntries(await Promise.all(NAMES.map(async (n) => [n, await loader(`${mode}_${n}.json`)]))) as WHOTables;
    const [day, month] = await Promise.all([load("day"), load("month")]);
    wfaDay ??= (day as unknown as Record<string, Record<Sex, LMSTable>>).wfa ?? null;
    instance = createAnthro(day, month);
    return instance;
  })();
  return loading;
}

export const anthroReady = (): boolean => instance !== null;

// ------------------------------------------------------------------ dates
export const parseDate = (s: string): Date => new Date(`${s}T00:00:00Z`);
export const daysBetween = (a: string, b: string): number => Math.round((parseDate(b).getTime() - parseDate(a).getTime()) / 86400000);
const addDays = (s: string, n: number): string => new Date(parseDate(s).getTime() + n * 86400000).toISOString().slice(0, 10);

// ------------------------------------------------------------------ z-scores
export interface ZScores {
  age_days: number | null; age_months: number | null;
  waz: number | null; haz: number | null; whz: number | null; muacz: number | null;
  flags: Record<string, boolean>;
}

const r3 = (v: number | null | undefined): number | null => (v === null || v === undefined || Number.isNaN(v) ? null : Number((Math.round(v * 1000) / 1000).toFixed(3)));
const flag = (name: string, z: number | null) => z !== null && (z < FLAG_LIMITS[name]![0] || z > FLAG_LIMITS[name]![1]);

export function zscores(a: AnthroInstance, sex: Sex, dob: string, on: string, weight_kg?: number | null,
  height_cm?: number | null, muac_mm?: number | null, oedema = false): ZScores {
  const days = daysBetween(dob, on);
  if (days < 0) return { age_days: days, age_months: null, waz: null, haz: null, whz: null, muacz: null, flags: {} };
  const r = a.compute({
    mode: "day", sex, age_days: days, oedema,
    ...(weight_kg ? { weight_kg } : {}), ...(height_cm ? { height_cm } : {}), ...(muac_mm ? { muac_mm } : {}),
  });
  const waz = r3(r.z_wfa), haz = r3(r.z_lhfa), whz = r3(r.z_wflh), muacz = r3(r.z_acfa);
  return {
    age_days: days, age_months: Math.round((days / DAYS_PER_MONTH) * 100) / 100, waz, haz, whz, muacz,
    flags: { waz: flag("waz", waz), haz: flag("haz", haz), whz: flag("whz", whz), muacz: flag("muacz", muacz) },
  };
}

// ------------------------------------------------------------------ safety rules (shared rules.json)
type Rules = typeof rulesJson;
const R: Rules = rulesJson;

export interface Safety { status: "SAM" | "MAM" | "normal" | null; tier: "sam" | "u6" | "mam" | null; codes: string[] }

export function classify(age: number | null, whz: number | null, waz: number | null, muac: number | null, oedema: boolean): Safety {
  const mk = (status: Safety["status"], codes: string[], u6 = false): Safety => ({
    status, codes, tier: status === "SAM" ? "sam" : u6 ? "u6" : status === "MAM" ? "mam" : null,
  });
  if (age === null) return mk(null, []);
  const u6 = R.infant_u6;
  if (age < u6.age_months_lt) {
    const codes: string[] = [];
    if (oedema && u6.oedema) codes.push("U6_OEDEMA");
    if (whz !== null && whz < u6.whz_lt) codes.push("U6_WHZ");
    if (waz !== null && waz < u6.waz_lt) codes.push("U6_WAZ");
    return mk(codes.length ? null : "normal", codes, codes.length > 0);
  }
  const w = R.wasting;
  if (!(age >= w.age_months.min && age < w.age_months.max_exclusive)) return mk(null, []);
  const codes: string[] = [];
  if (oedema && w.sam.oedema) codes.push("SAM_OEDEMA");
  if (whz !== null && whz < w.sam.whz_lt) codes.push("SAM_WHZ");
  if (muac !== null && muac < w.sam.muac_mm_lt) codes.push("SAM_MUAC");
  if (codes.length) return mk("SAM", codes);
  if (whz !== null && whz < w.mam.whz_lt) codes.push("MAM_WHZ");
  if (muac !== null && muac < w.mam.muac_mm_lt) codes.push("MAM_MUAC");
  if (codes.length) return mk("MAM", codes);
  if (whz === null && muac === null) return mk(null, []);
  return mk("normal", []);
}

/** WHO 2023 wasting status used by the guard's "would be SAM" check (growth/zscores.py nutrition_status). */
export function nutritionStatus(whz: number | null, muac: number | null, oedema: boolean, age: number | null): "SAM" | "MAM" | "normal" | null {
  if (oedema) return "SAM";
  if (whz === null && muac === null) return null;
  const useMuac = muac !== null && (age === null || (age >= 6 && age < 60));
  if ((whz !== null && whz < -3) || (useMuac && muac! < 115)) return "SAM";
  if ((whz !== null && whz < -2) || (useMuac && muac! < 125)) return "MAM";
  return "normal";
}

// ------------------------------------------------------------------ data-quality guard
export interface Reading { on: string; weight_kg?: number | null; height_cm?: number | null; muac_mm?: number | null; oedema?: boolean }
export interface Prior { on: string; weight_kg: number | null; height_cm: number | null }
export interface Issue { code: string; severity: "info" | "warn" | "block"; params: Record<string, string | number | null>; message_hi: string; message_en: string }
export interface DQResult { status: "ok" | "warn" | "block"; issues: Issue[]; codes: string[]; z: ZScores; would_be_sam: boolean; confirm_today: boolean; suggested: Record<string, number> | null }

const MESSAGES = messagesJson as Record<string, { hi: string; en: string; severity: string }>;
const WEIGHT_DROP_PCT = -0.10, WEIGHT_JUMP_PCT = 0.12, CHANGE_WINDOW_DAYS = 35, LENGTH_DECREASE_CM = 1.5, MAX_AGE_MONTHS = 72;

/** Python's str.format for {name} placeholders; Python floats print like "-5.32" (repr). */
const fmtParam = (v: string | number | null): string =>
  v === null ? "None" : typeof v === "number" && Number.isInteger(v) ? v.toFixed(1) : String(v); // floats: 72 -> "72.0"
function issue(code: string, severity: Issue["severity"], params: Issue["params"] = {}): Issue {
  const m = MESSAGES[code] ?? { hi: code, en: code };
  const fill = (t: string) => t.replace(/\{(\w+)\}/g, (_, k: string) => (k in params ? fmtParam(params[k]!) : `{${k}}`));
  return { code, severity, params, message_hi: fill(m.hi), message_en: fill(m.en) };
}
const fmt1 = (x: number) => x.toFixed(1);
/** Python round(x, n): round half to even on the binary value; toFixed is close enough for 1 dp display values. */
const round1 = (x: number) => Number(x.toFixed(1));

function when(prevOn: string, on: string): [string, string] {
  const gap = daysBetween(prevOn, on);
  if (gap >= 20 && gap <= 45) return ["पिछले महीने", "Last month"];
  if (gap < 20) return [`${gap} दिन पहले`, `${gap} days ago`];
  const [y, m, d] = prevOn.split("-");
  return [`पिछली बार (${d}-${m})`, `Last time (${y}-${m}-${d})`];
}

// LMS inverse for the expected-gain rule (growth/zscores.py value_at_z on the wfa table).
type LMSTable = { i: number[]; l: number[]; m: number[]; s: number[] };
let wfaDay: Record<Sex, LMSTable> | null = null;
export function setWfaTable(t: Record<Sex, LMSTable>): void { wfaDay = t; }
const lmsValue = (L: number, M: number, S: number, z: number) => (Math.abs(L) < 1e-10 ? M * Math.exp(S * z) : M * Math.pow(1 + L * S * z, 1 / L));
function valueAtZ(sex: Sex, day: number, z: number): number | null {
  const t = wfaDay?.[sex];
  if (!t) return null;
  const idx = t.i.indexOf(Math.round(day));
  if (idx < 0) return null;
  const L = t.l[idx]!, M = t.m[idx]!, S = t.s[idx]!;
  if (z >= -3 && z <= 3) return lmsValue(L, M, S, z);
  if (z > 3) { const a = lmsValue(L, M, S, 3), b = lmsValue(L, M, S, 2); return a + (z - 3) * (a - b); }
  const a = lmsValue(L, M, S, -3), b = lmsValue(L, M, S, -2);
  return a + (z + 3) * (b - a);
}
function expectedGain(sex: Sex, fromDays: number, toDays: number, waz: number): number | null {
  const a = valueAtZ(sex, Math.min(fromDays, 1826), waz), b = valueAtZ(sex, Math.min(toDays, 1826), waz);
  return a === null || b === null ? null : b - a;
}

function unitSlipWeight(a: AnthroInstance, sex: Sex, dob: string, r: Reading): number | null {
  const w = r.weight_kg;
  if (w === null || w === undefined) return null;
  const cands: number[] = [];
  if (w > 30) cands.push(round1(w / 10));
  if (w < 1.6 && daysBetween(dob, r.on) > 60) cands.push(round1(w * 10));
  for (const c of cands) {
    const z = zscores(a, sex, dob, r.on, c);
    if (z.waz !== null && z.waz >= -4.5 && z.waz <= 4) return c;
  }
  return null;
}

export function dqCheck(a: AnthroInstance, sex: Sex, dob: string, reading: Reading, history: Prior[], today: string): DQResult {
  const issues: Issue[] = [];
  let suggested: Record<string, number> | null = null;
  if (daysBetween(today, reading.on) > 0) issues.push(issue("DQ_FUTURE_DATE", "block"));
  if (daysBetween(dob, reading.on) < 0) issues.push(issue("DQ_BEFORE_DOB", "block"));
  const ageMonths = daysBetween(dob, reading.on) / DAYS_PER_MONTH;
  if (ageMonths > MAX_AGE_MONTHS) issues.push(issue("DQ_AGE_GT_72", "block", { age_months: Math.round(ageMonths * 10) / 10 }));

  const slip = unitSlipWeight(a, sex, dob, reading);
  if (slip !== null) {
    issues.push(issue("DQ_UNIT_SLIP", "block", { value: reading.weight_kg!, suggested: fmt1(slip) }));
    suggested = { weight_kg: slip };
  }
  if (reading.height_cm != null && reading.height_cm < 3) {
    const cand = round1(reading.height_cm * 100);
    issues.push(issue("DQ_HEIGHT_UNIT_SLIP", "block", { value: reading.height_cm, suggested: cand }));
    suggested = { ...(suggested ?? {}), height_cm: cand };
  }
  const z: ZScores = daysBetween(dob, reading.on) >= 0
    ? zscores(a, sex, dob, reading.on, reading.weight_kg, reading.height_cm, reading.muac_mm, !!reading.oedema)
    : { age_days: null, age_months: null, waz: null, haz: null, whz: null, muacz: null, flags: {} };
  if (slip === null) {
    if (z.flags.whz) issues.push(issue("DQ_WHZ_IMPLAUSIBLE", "block", { whz: z.whz }));
    if (z.flags.waz) issues.push(issue("DQ_WAZ_IMPLAUSIBLE", "block", { waz: z.waz }));
  }
  if (z.flags.haz) issues.push(issue("DQ_HAZ_IMPLAUSIBLE", "block", { haz: z.haz }));

  const prior = history.filter((h) => daysBetween(h.on, reading.on) > 0).sort((x, y) => daysBetween(y.on, x.on));
  const prevW = [...prior].reverse().find((h) => h.weight_kg !== null);
  if (slip === null && reading.weight_kg != null && prevW?.weight_kg) {
    const gap = daysBetween(prevW.on, reading.on);
    if (gap <= CHANGE_WINDOW_DAYS) {
      const pct = (reading.weight_kg - prevW.weight_kg) / prevW.weight_kg;
      const [whenHi, whenEn] = when(prevW.on, reading.on);
      const diff = Math.abs(reading.weight_kg - prevW.weight_kg);
      const params = { prev: fmt1(prevW.weight_kg), diff: fmt1(diff), when: whenHi, when_en: whenEn, pct: Math.round(pct * 1000) / 10 };
      const prevWaz = daysBetween(dob, prevW.on) >= 0 ? zscores(a, sex, dob, prevW.on, prevW.weight_kg).waz : null;
      const expected = expectedGain(sex, daysBetween(dob, prevW.on), daysBetween(dob, reading.on), prevWaz ?? 0) ?? 0;
      const excess = (reading.weight_kg - prevW.weight_kg - Math.max(expected, 0)) / prevW.weight_kg;
      if (pct < WEIGHT_DROP_PCT) issues.push(issue("DQ_WEIGHT_DROP", "warn", params));
      else if (excess > WEIGHT_JUMP_PCT) issues.push(issue("DQ_WEIGHT_JUMP", "warn", params));
    }
  }
  const prevH = [...prior].reverse().find((h) => h.height_cm !== null);
  if (reading.height_cm != null && reading.height_cm >= 3 && prevH?.height_cm) {
    const dec = prevH.height_cm - reading.height_cm;
    if (dec > LENGTH_DECREASE_CM) issues.push(issue("DQ_LENGTH_DECREASE", "warn", { prev: fmt1(prevH.height_cm), diff: fmt1(dec) }));
  }
  let status: DQResult["status"] = "ok";
  if (issues.some((i) => i.severity === "block")) status = "block";
  else if (issues.some((i) => i.severity === "warn")) status = "warn";
  const face = nutritionStatus(z.whz, reading.muac_mm ?? null, !!reading.oedema, z.age_months);
  const wouldBeSam = face === "SAM" && slip === null;
  if (wouldBeSam && status !== "ok") issues.push(issue("DQ_CONFIRM_SAM", "info"));
  return { status, issues, codes: issues.map((i) => i.code), z, would_be_sam: wouldBeSam, confirm_today: wouldBeSam && status !== "ok", suggested };
}

export { addDays };
