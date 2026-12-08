// Role picker with seeded demo users, PIN 1234, privacy notice + consent, "Demo environment · synthetic data".
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { Button, Card, ErrorBox, Icon, Spinner } from "../../components/ui";
import { api, isOfflineError } from "../../lib/api/client";
import type { User } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { HOME, login, useSession } from "../../lib/session";

const NOTICE_VERSION = "2026-12-v1";

export function Login() {
  const { t, lang, setLang, pick } = useI18n();
  const session = useSession();
  const nav = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from;
  const users = useQuery({ queryKey: ["demo-users"], queryFn: api.demoUsers, retry: 1 });
  const [picked, setPicked] = useState<User | null>(null);
  const [pin, setPin] = useState("");
  const [consent, setConsent] = useState(() => localStorage.getItem("ps.consent") === "1");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);

  if (session) return <Navigate to={from ?? HOME[session.user.role]} replace />;

  const submit = async () => {
    if (!picked) return;
    setBusy(true); setErr(null);
    try {
      localStorage.setItem("ps.consent", "1");
      const s = await login(picked.id, pin);
      void api.consent(NOTICE_VERSION).catch(() => undefined);
      nav(from ?? HOME[s.user.role], { replace: true });
    } catch (e) {
      setErr(isOfflineError(e) ? t("login.offline") : t("login.error"));
    } finally { setBusy(false); }
  };

  const list = users.data?.users ?? [];
  const shown = showAll ? list : list.filter((u) => u.featured);
  return (
    <div className="mx-auto min-h-screen max-w-md bg-slate-100">
      <header className="bg-navy px-4 py-4 text-white">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">{t("app.name")}</h1>
            <p className="text-sm opacity-80">{lang === "hi" ? "Poshan Sajag" : "पोषण सजग"}</p>
          </div>
          <button type="button" className="tap rounded-lg px-3 text-sm ring-1 ring-white/40" onClick={() => setLang(lang === "hi" ? "en" : "hi")}>
            {lang === "hi" ? "English" : "हिंदी"}
          </button>
        </div>
      </header>
      <div className="bg-amber-100 px-4 py-2 text-center text-sm font-bold text-amber-900" data-testid="synthetic-banner">{t("app.synthetic")}</div>
      <main className="space-y-3 p-3">
        <h2 className="text-lg font-semibold">{t("login.pick")}</h2>
        {users.isLoading && <Spinner />}
        {users.isError && <ErrorBox error={users.error} onRetry={() => void users.refetch()} />}
        <div className="grid gap-2">
          {shown.map((u) => (
            <button key={u.id} type="button" onClick={() => { setPicked(u); setPin(""); setErr(null); }} data-testid={`user-${u.id}`}
              className={`tap flex items-center gap-3 rounded-xl bg-white p-3 text-left ring-2 ${picked?.id === u.id ? "ring-navy" : "ring-transparent"}`}>
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-navy/10 text-navy"><Icon name="users" /></span>
              <span className="min-w-0">
                <span className="block font-semibold">{pick(u.name_hi, u.name)}</span>
                <span className="block truncate text-sm text-slate-600">
                  {pick(u.role_hi, u.role_en)}{u.awc ? ` · ${u.awc}` : u.sector ? ` · ${u.sector}` : ""}{u.village_hi ? ` · ${pick(u.village_hi, u.village)}` : ""}
                </span>
              </span>
            </button>
          ))}
        </div>
        {list.length > shown.length || showAll ? (
          <button type="button" className="tap text-sm text-navy underline" onClick={() => setShowAll(!showAll)}>
            {showAll ? "−" : `+ ${list.length - shown.length}`}
          </button>
        ) : null}

        {picked && (
          <Card className="space-y-3">
            <label className="block">
              <span className="text-sm font-semibold">{t("login.pin")}</span>
              <input type="password" inputMode="numeric" autoComplete="off" maxLength={8} value={pin} data-testid="pin"
                onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} onKeyDown={(e) => e.key === "Enter" && void submit()}
                className="mt-1 w-full rounded-lg border border-slate-300 p-3 text-2xl tracking-widest" />
              <span className="text-xs text-slate-600">{t("login.pin_hint", { pin: users.data?.pin_hint ?? "1234" })}</span>
            </label>
            <details className="rounded-lg bg-slate-50 p-2 text-sm" open={!consent}>
              <summary className="cursor-pointer font-semibold">{t("login.privacy_title")}</summary>
              <p className="mt-1 text-slate-700">{t("login.privacy")}</p>
            </details>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="h-6 w-6" checked={consent} onChange={(e) => setConsent(e.target.checked)} data-testid="consent" />
              {t("login.consent")}
            </label>
            {err && <p className="text-sm font-semibold text-tier-red" role="alert">{err}</p>}
            <Button className="w-full" disabled={!consent || pin.length < 4 || busy} onClick={() => void submit()} data-testid="login-go">
              {busy ? t("common.loading") : t("login.go")}
            </Button>
          </Card>
        )}
        <nav className="flex flex-wrap justify-center gap-3 pt-2 text-sm" aria-label="evidence">
          {[["/evidence", "साक्ष्य", "Evidence"], ["/impact", "असर", "Impact"], ["/responsible-ai", "ज़िम्मेदार AI", "Responsible AI"], ["/architecture", "ढाँचा", "Architecture"]].map(([to, hi, en]) => (
            <Link key={to} to={to!} className="tap flex items-center text-navy underline">{pick(hi, en)}</Link>
          ))}
        </nav>
      </main>
    </div>
  );
}
