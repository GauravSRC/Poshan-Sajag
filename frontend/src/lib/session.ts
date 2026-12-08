import { useSyncExternalStore } from "react";
import { api, getSession, setSession, type Session } from "./api/client";
import type { Role } from "./api/types";
import { clearDevice, warmCache } from "./offline/sync";
import { getMeta, setMeta } from "./offline/db";

let snapshot = getSession();
const subs = new Set<() => void>();
window.addEventListener("ps-session", () => { snapshot = getSession(); subs.forEach((f) => f()); });

export function useSession(): Session | null {
  return useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => snapshot);
}

export const HOME: Record<Role, string> = { aww: "/today", supervisor: "/sector", cdpo: "/block", anm: "/handoffs", admin: "/block" };

export async function login(userId: string, pin: string): Promise<Session> {
  const r = await api.login(userId, pin);
  // A different person on this phone: drop the previous user's offline cache and outbox.
  if ((await getMeta<string>("owner")) !== r.user.id) { await clearDevice(); await setMeta("owner", r.user.id); }
  const s: Session = { token: r.access_token, user: r.user, expires: Date.now() + r.expires_in * 1000 };
  setSession(s);
  if (r.user.role === "aww" && r.user.awc) void warmCache(r.user.awc);
  return s;
}

export function logout(): void {
  setSession(null);
}
