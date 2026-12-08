// Language, text size, voice service, offline readiness, outbox, install, clear device data, log out.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Card, Icon } from "../../components/ui";
import { api } from "../../lib/api/client";
import { FONT_SIZES, useI18n } from "../../lib/i18n/i18n";
import { clearDevice, dropFailed, flush, outboxRows, useSync, warmCache } from "../../lib/offline/sync";
import { logout, useSession } from "../../lib/session";

type InstallEvent = Event & { prompt: () => Promise<void> };
let deferred: InstallEvent | null = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferred = e as InstallEvent; });

export function Settings() {
  const { t, lang, setLang, font, setFont } = useI18n();
  const s = useSession();
  const sync = useSync();
  const voice = useQuery({ queryKey: ["voice-status"], queryFn: api.voiceStatus, enabled: sync.online, retry: false });
  const outbox = useQuery({ queryKey: ["outbox", sync.pending, sync.failed], queryFn: outboxRows });
  const [canInstall, setCanInstall] = useState(!!deferred);
  useEffect(() => {
    const h = () => setCanInstall(true);
    window.addEventListener("beforeinstallprompt", h);
    return () => window.removeEventListener("beforeinstallprompt", h);
  }, []);
  const sw = "serviceWorker" in navigator && !!navigator.serviceWorker.controller;
  return (
    <div className="space-y-3">
      <h2 className="text-xl font-bold">{t("settings.title")}</h2>
      <Link to="/review" className="tap flex items-center rounded-xl bg-white p-3 font-semibold text-navy ring-1 ring-slate-200">{t("settings.review")}</Link>
      <Card className="space-y-3">
        <div>
          <p className="text-sm font-semibold">{t("settings.lang")}</p>
          <div className="mt-1 grid grid-cols-2 gap-2">
            <Button variant={lang === "hi" ? "primary" : "outline"} onClick={() => setLang("hi")}>हिंदी</Button>
            <Button variant={lang === "en" ? "primary" : "outline"} onClick={() => setLang("en")}>English</Button>
          </div>
        </div>
        <div>
          <p className="text-sm font-semibold">{t("settings.font")}</p>
          <div className="mt-1 grid grid-cols-3 gap-2">
            {FONT_SIZES.map((n) => (
              <Button key={n} variant={font === n ? "primary" : "outline"} onClick={() => setFont(n)} aria-label={`${n}px`}>
                <span style={{ fontSize: n }}>अ</span>
              </Button>
            ))}
          </div>
        </div>
      </Card>
      <Card className="space-y-1 text-sm">
        <p className="flex justify-between"><span>{t("settings.offline")}</span><b>{sw && sync.cacheReady ? "✓" : sw ? "…" : "✗"}</b></p>
        <p className="flex justify-between"><span>{t("settings.voice")}</span>
          <b>{voice.data?.asr_order.filter((p) => p.configured || p.client_side).map((p) => p.name).join(" → ") ?? "—"}</b></p>
        <p className="flex justify-between"><span>LLM</span><b>{voice.data?.llm.name ?? "—"}</b></p>
        <div className="flex gap-2 pt-2">
          <Button variant="outline" icon="sync" disabled={!sync.online || sync.syncing} onClick={() => { void flush(); if (s?.user.awc) void warmCache(s.user.awc); }}>{t("sync.now")}</Button>
          {canInstall && <Button variant="outline" onClick={() => void deferred?.prompt()}>{t("settings.install")}</Button>}
        </div>
      </Card>
      {(outbox.data?.length ?? 0) > 0 && (
        <Card className="text-sm">
          <p className="font-semibold">{t("sync.pending", { n: sync.pending })}</p>
          <ul className="mt-1 space-y-1">
            {outbox.data!.map((r) => (
              <li key={r.client_id} className="flex justify-between gap-2">
                <span>{r.kind} · {r.child_id ?? r.measurement_id ?? r.action_id}</span>
                <span className={r.status === "failed" ? "text-tier-red" : "text-slate-600"} title={r.error}>{r.status}{r.tries ? ` · ${r.tries}` : ""}</span>
              </li>
            ))}
          </ul>
          {sync.failed > 0 && <Button variant="ghost" className="mt-1" onClick={() => void dropFailed()}>✗ {t("sync.failed", { n: sync.failed })}</Button>}
        </Card>
      )}
      <Card className="space-y-2">
        <Button variant="outline" className="w-full" onClick={() => { if (confirm(t("settings.clear") + "?")) void clearDevice(); }}>
          <Icon name="close" /> {t("settings.clear")}
        </Button>
        <Button variant="danger" className="w-full" onClick={logout}>{t("nav.logout")}</Button>
      </Card>
      <p className="text-center text-xs text-slate-600">{t("app.synthetic_short")}</p>
    </div>
  );
}
