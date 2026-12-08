// Mobile-first worker shell (360x640): navy app bar with sync status, synthetic-data banner, bottom nav.
import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { StatusPanel } from "../components/StatusPanel";
import { SyncStatus } from "../components/SyncStatus";
import { Icon, SyntheticBanner } from "../components/ui";
import { useI18n } from "../lib/i18n/i18n";
import { useSession } from "../lib/session";

export function WorkerLayout({ back = false }: { back?: boolean }) {
  const { t, pick } = useI18n();
  const s = useSession();
  const nav = useNavigate();
  const [status, setStatus] = useState(false);
  const isAww = s?.user.role === "aww";
  return (
    <div className="mx-auto flex min-h-screen max-w-md flex-col bg-slate-100">
      <header className="sticky top-0 z-30 bg-navy text-white shadow">
        <div className="flex items-center gap-2 px-2 py-1">
          {back ? (
            <button type="button" className="tap" aria-label={t("common.back")} onClick={() => (history.length > 1 ? nav(-1) : nav("/"))}>
              <Icon name="back" className="h-6 w-6" />
            </button>
          ) : null}
          <button type="button" className="min-w-0 flex-1 text-left" onClick={() => setStatus(true)} aria-label={t("demo.status")}>
            <h1 className="truncate text-lg font-bold leading-tight">{t("app.name")}</h1>
            {s && <p className="truncate text-xs opacity-80">{pick(s.user.name_hi, s.user.name)} · {s.user.awc ?? s.user.role_en}</p>}
          </button>
          {isAww && <SyncStatus compact />}
        </div>
        <SyntheticBanner />
      </header>
      <main className="flex-1 p-3 pb-24"><Outlet /></main>
      {isAww && (
        <nav className="fixed inset-x-0 bottom-0 z-30 mx-auto flex max-w-md border-t border-slate-200 bg-white" aria-label="main">
          {[["/today", "list", "nav.today"], ["/followups", "calendar", "nav.followups"], ["/settings", "settings", "nav.settings"]].map(([to, icon, key]) => (
            <NavLink key={to} to={to!} className={({ isActive }) =>
              `tap flex flex-1 flex-col items-center py-2 text-xs ${isActive ? "font-bold text-navy" : "text-slate-600"}`}>
              <Icon name={icon!} className="h-6 w-6" />{t(key!)}
            </NavLink>
          ))}
        </nav>
      )}
      {status && <StatusPanel onClose={() => setStatus(false)} />}
    </div>
  );
}
