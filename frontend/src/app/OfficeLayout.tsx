// Supervisor / CDPO / ANM / judge shell: wider layout, top navigation per role (lazy-loaded chunk).
import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { StatusPanel } from "../components/StatusPanel";
import { Icon, SyntheticBanner } from "../components/ui";
import { useI18n } from "../lib/i18n/i18n";
import { logout, useSession } from "../lib/session";
import type { Role } from "../lib/api/types";

const LINKS: Record<Role, [string, string][]> = {
  supervisor: [["/sector", "nav.dashboard"], ["/sector/escalations", "nav.escalations"], ["/sector/linkage", "nav.linkage"], ["/sector/integrity", "nav.integrity"], ["/handoffs", "nav.handoffs"], ["/evidence", "nav.evidence"]],
  cdpo: [["/block", "nav.block"], ["/block/equity", "nav.equity"], ["/sector/integrity", "nav.integrity"], ["/sector/escalations", "nav.escalations"], ["/sector/linkage", "nav.linkage"], ["/evidence", "nav.evidence"]],
  admin: [["/block", "nav.block"], ["/block/equity", "nav.equity"], ["/sector/escalations", "nav.escalations"], ["/evidence", "nav.evidence"]],
  anm: [["/handoffs", "nav.handoffs"]],
  aww: [],
};

export default function OfficeLayout() {
  const { t, lang, setLang, pick } = useI18n();
  const s = useSession();
  const [status, setStatus] = useState(false);
  if (!s) return null;
  return (
    <div className="min-h-screen bg-slate-100">
      <header className="sticky top-0 z-30 bg-navy text-white shadow">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2">
          <button type="button" onClick={() => setStatus(true)} className="text-left" title={t("demo.status")}>
            <span className="block text-lg font-bold leading-tight">{t("app.name")}</span>
            <span className="block text-xs opacity-80">{pick(s.user.name_hi, s.user.name)} · {pick(s.user.role_hi, s.user.role_en)}{s.user.sector ? ` · ${s.user.sector}` : ""}</span>
          </button>
          <nav className="flex flex-1 flex-wrap gap-1" aria-label="main">
            {LINKS[s.user.role].map(([to, key]) => (
              <NavLink key={to} to={to} end className={({ isActive }) => `tap flex items-center rounded-lg px-3 text-sm ${isActive ? "bg-white/15 font-bold" : "opacity-90 hover:bg-white/10"}`}>
                {t(key)}
              </NavLink>
            ))}
          </nav>
          <button type="button" className="tap rounded-lg px-2 text-sm" onClick={() => setLang(lang === "hi" ? "en" : "hi")}>{lang === "hi" ? "English" : "हिंदी"}</button>
          <button type="button" className="tap flex items-center gap-1 rounded-lg px-2 text-sm" onClick={logout}><Icon name="back" className="h-4 w-4" />{t("nav.logout")}</button>
        </div>
        <SyntheticBanner />
      </header>
      <main className="mx-auto max-w-6xl p-3 pb-24"><Outlet /></main>
      {status && <StatusPanel onClose={() => setStatus(false)} />}
    </div>
  );
}
