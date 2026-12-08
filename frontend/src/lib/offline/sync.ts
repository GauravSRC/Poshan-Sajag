// Offline cache + outbox. Reads go network-first and fall back to the encrypted cache; writes go to the
// outbox and are flushed to /sync (idempotent by client_id) when online, with exponential backoff.
// The server stays authoritative: after a flush the fresh today list replaces the cached one.
import { useSyncExternalStore } from "react";
import { api, getSession, isOfflineError, ApiError } from "../api/client";
import type { ChildCard, SyncResult, TodayList } from "../api/types";
import { open, seal, sessionKey } from "./crypto";
import { db, getMeta, setMeta, wipe, type MutationKind, type OutboxRow } from "./db";

export interface SyncState {
  online: boolean; syncing: boolean; lastSync: string | null; pending: number; failed: number;
  lastError: string | null; cacheReady: boolean;
}
let state: SyncState = {
  online: typeof navigator === "undefined" ? true : navigator.onLine,
  syncing: false, lastSync: null, pending: 0, failed: 0, lastError: null, cacheReady: false,
};
const listeners = new Set<() => void>();
function set(patch: Partial<SyncState>) {
  state = { ...state, ...patch };
  listeners.forEach((l) => l());
}
export const getSyncState = () => state;
export function useSync(): SyncState {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, getSyncState, getSyncState);
}

// ------------------------------------------------------------------ encrypted cache
async function key(): Promise<CryptoKey | null> {
  const s = getSession();
  return s ? sessionKey(s.token) : null;
}
export async function putCached(k: string, value: unknown): Promise<void> {
  const kk = await key();
  if (kk) await db.sealed.put({ key: k, sealed: await seal(kk, value), at: Date.now() });
}
export async function getCached<T>(k: string): Promise<T | null> {
  const kk = await key();
  const row = await db.sealed.get(k);
  return kk && row ? open<T>(kk, row.sealed) : null;
}

/** Network first; on a network failure serve the cached copy (marked offline). */
export async function cachedFetch<T>(k: string, fetcher: () => Promise<T>): Promise<{ data: T; offline: boolean }> {
  try {
    const data = await fetcher();
    if (!state.online) set({ online: true });
    void putCached(k, data);
    return { data, offline: false };
  } catch (e) {
    if (!isOfflineError(e)) throw e;
    set({ online: false });
    const data = await getCached<T>(k);
    if (data === null) throw e;
    return { data, offline: true };
  }
}

// ------------------------------------------------------------------ outbox
export const newClientId = (): string =>
  `c-${Date.now().toString(36)}-${crypto.getRandomValues(new Uint32Array(1))[0]!.toString(36)}`;

export async function enqueue(m: { kind: MutationKind; child_id?: string; measurement_id?: string; action_id?: number; payload: Record<string, unknown>; client_id?: string }): Promise<string> {
  const client_id = m.client_id ?? newClientId();
  await db.outbox.put({ ...m, client_id, created: Date.now(), tries: 0, next_at: 0, status: "pending" });
  await counts();
  void flush();
  return client_id;
}
export const outboxRows = () => db.outbox.orderBy("created").toArray();
export async function dropFailed(): Promise<void> {
  await db.outbox.where("status").equals("failed").delete();
  await counts();
}
async function counts() {
  const [pending, failed] = await Promise.all([
    db.outbox.where("status").equals("pending").count(), db.outbox.where("status").equals("failed").count(),
  ]);
  set({ pending, failed });
}

const BASE_DELAY = 2000, MAX_DELAY = 5 * 60_000;
export const backoff = (tries: number): number => Math.min(MAX_DELAY, BASE_DELAY * 2 ** Math.max(0, tries - 1));
let timer: ReturnType<typeof setTimeout> | null = null;
let running: Promise<void> | null = null;

export function flush(): Promise<void> {
  running ??= doFlush().finally(() => { running = null; });
  return running;
}

async function doFlush(): Promise<void> {
  if (!getSession()) return;
  const now = Date.now();
  const rows = (await outboxRows()).filter((r) => r.status === "pending");
  const due = rows.filter((r) => r.next_at <= now);
  if (!due.length) { scheduleNext(rows); return; }
  set({ syncing: true });
  try {
    const res: SyncResult = await api.sync(due.map(toMutation));
    for (const r of res.results) {
      if (r.ok) await db.outbox.delete(r.client_id);
      else await db.outbox.update(r.client_id, { status: "failed", error: JSON.stringify(r.error ?? r.status).slice(0, 200) });
    }
    if (res.today) await putCached(`today:${res.today.awc}`, res.today);
    await setMeta("lastSync", res.server_time);
    set({ lastSync: res.server_time, lastError: null, online: true });
  } catch (e) {
    const offline = isOfflineError(e);
    for (const r of due) {
      const tries = r.tries + 1;
      await db.outbox.update(r.client_id, { tries, next_at: Date.now() + backoff(tries) });
    }
    set({ lastError: offline ? "offline" : e instanceof ApiError ? `HTTP ${e.status}` : String(e), ...(offline ? { online: false } : {}) });
  } finally {
    set({ syncing: false });
    await counts();
    scheduleNext(await outboxRows());
  }
}

function scheduleNext(rows: OutboxRow[]) {
  if (timer) clearTimeout(timer);
  const pending = rows.filter((r) => r.status === "pending");
  if (!pending.length) return;
  const wait = Math.max(500, Math.min(...pending.map((r) => r.next_at)) - Date.now());
  timer = setTimeout(() => void flush(), wait);
}

const toMutation = (r: OutboxRow) => ({
  client_id: r.client_id, kind: r.kind, child_id: r.child_id, measurement_id: r.measurement_id, action_id: r.action_id, payload: r.payload,
});

// ------------------------------------------------------------------ warm the cache for offline use
/** Today list, register and the child cards most likely needed today (own centre only). */
export async function warmCache(awc: string): Promise<void> {
  try {
    const today = await api.today(awc);
    await putCached(`today:${awc}`, today);
    const roster = await api.roster(awc);
    await putCached(`roster:${awc}`, roster);
    const ids = [...today.items.map((i) => i.child.id), ...today.more_ids].slice(0, 15);
    for (const id of ids) {
      const card: ChildCard = await api.child(id, "offline cache for today's visits");
      await putCached(`card:${id}`, card);
    }
    const t = new Date().toISOString();
    await setMeta("lastSync", t);
    set({ lastSync: t, cacheReady: true });
  } catch (e) {
    if (!isOfflineError(e)) set({ lastError: String(e) });
  }
}

export async function clearDevice(): Promise<void> {
  await wipe();
  set({ pending: 0, failed: 0, lastSync: null, cacheReady: false });
}

/** Call once at start-up. */
export async function initSync(): Promise<void> {
  const last = await getMeta<string>("lastSync");
  const cards = await db.sealed.count();
  set({ lastSync: last ?? null, cacheReady: cards > 0 });
  await counts();
  window.addEventListener("online", () => { set({ online: true }); void flush(); });
  window.addEventListener("offline", () => set({ online: false }));
  void flush();
}

export type { TodayList };
