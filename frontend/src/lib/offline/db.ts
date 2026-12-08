// IndexedDB stores (Dexie): the worker's own centre only.
//   sealed  - encrypted JSON blobs: today list, roster, child cards (identity data)
//   outbox  - measurements and action outcomes waiting to be sent to /sync
//   meta    - non-identifying state (last sync time, user id the cache belongs to)
import { Dexie, type EntityTable } from "dexie";
import type { Sealed } from "./crypto";

export interface SealedRow { key: string; sealed: Sealed; at: number }
export type MutationKind = "measurement" | "confirm" | "correct" | "action";
export interface OutboxRow {
  client_id: string; kind: MutationKind; child_id?: string; measurement_id?: string; action_id?: number;
  payload: Record<string, unknown>; created: number; tries: number; next_at: number;
  status: "pending" | "failed"; error?: string;
}
export interface MetaRow { key: string; value: unknown }

class PoshanDB extends Dexie {
  sealed!: EntityTable<SealedRow, "key">;
  outbox!: EntityTable<OutboxRow, "client_id">;
  meta!: EntityTable<MetaRow, "key">;
  constructor() {
    super("poshan-sajag");
    this.version(1).stores({ sealed: "key", outbox: "client_id, status, created", meta: "key" });
  }
}

export const db = new PoshanDB();

export async function getMeta<T>(key: string): Promise<T | undefined> {
  return (await db.meta.get(key))?.value as T | undefined;
}
export const setMeta = (key: string, value: unknown) => db.meta.put({ key, value });

export async function wipe(): Promise<void> {
  await Promise.all([db.sealed.clear(), db.outbox.clear(), db.meta.clear()]);
}
