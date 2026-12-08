// Shared bits for the public judge pages (/evidence, /impact, /responsible-ai, /architecture).
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { Card, ErrorBox, Spinner, SyntheticBanner } from "../../components/ui";
import { api } from "../../lib/api/client";
import { useI18n } from "../../lib/i18n/i18n";
import { HOME, useSession } from "../../lib/session";

const LINKS: [string, string, string][] = [
  ["/evidence", "साक्ष्य", "Evidence"], ["/impact", "असर", "Impact"],
  ["/responsible-ai", "ज़िम्मेदार AI", "Responsible AI"], ["/architecture", "ढाँचा", "Architecture"],
];

export default function JudgeLayout() {
  const { lang, setLang, pick, t } = useI18n();
  const s = useSession();
  return (
    <div className="min-h-screen bg-slate-100">
      <header className="sticky top-0 z-30 bg-navy text-white shadow">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-1 px-3 py-2">
          <NavLink to={s ? HOME[s.user.role] : "/login"} className="mr-2 text-lg font-bold">{t("app.name")}</NavLink>
          <nav className="flex flex-1 flex-wrap gap-1" aria-label="evidence">
            {LINKS.map(([to, hi, en]) => (
              <NavLink key={to} to={to} className={({ isActive }) => `tap flex items-center rounded-lg px-3 text-sm ${isActive ? "bg-white/15 font-bold" : "hover:bg-white/10"}`}>{pick(hi, en)}</NavLink>
            ))}
          </nav>
          <button type="button" className="tap rounded-lg px-2 text-sm" onClick={() => setLang(lang === "hi" ? "en" : "hi")}>{lang === "hi" ? "English" : "हिंदी"}</button>
        </div>
        <SyntheticBanner />
      </header>
      <main className="mx-auto max-w-5xl space-y-4 p-3 pb-24"><Outlet /></main>
    </div>
  );
}

export function Load<T>({ path, children }: { path: string; children: (d: T) => ReactNode }) {
  const q = useQuery({ queryKey: ["evidence", path], queryFn: () => api.evidence<T>(path), placeholderData: (prev) => prev });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  return <>{children(q.data!)}</>;
}

export function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <Card>
      <h2 className="text-lg font-bold">{title}</h2>
      {note && <p className="mb-2 text-xs text-slate-600">{note}</p>}
      <div className="space-y-2 text-sm">{children}</div>
    </Card>
  );
}

export function Table({ head, rows, label }: { head: string[]; rows: ReactNode[][]; label: string }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={`${label} table`}>
      <table className="w-full text-sm" aria-label={label}>
        <thead className="text-left text-xs text-slate-600"><tr>{head.map((h, i) => <th key={i} className="p-1">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-slate-100">{r.map((c, j) => <td key={j} className="p-1 align-top">{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function Bar({ value, max, label, colour = "#0d366b" }: { value: number; max: number; label: string; colour?: string }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-3 rounded" style={{ width: `${max ? (value / max) * 70 : 0}%`, background: colour, minWidth: value ? 2 : 0 }} />
      <span className="text-xs">{label}</span>
    </div>
  );
}

export const pct = (v: number | null | undefined, d = 1): string => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(d)}%`);
