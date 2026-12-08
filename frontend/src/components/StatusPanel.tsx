// Demo status panel: API reachable, model version, linkage F1, voice and LLM providers, offline-ready, last sync.
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api/client";
import { useI18n } from "../lib/i18n/i18n";
import { useSync } from "../lib/offline/sync";
import { Icon, Modal, fmtTime } from "./ui";

function Row({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-2 border-b border-slate-100 py-2 text-sm">
      <span className="text-slate-600">{label}</span>
      <span className={`flex items-center gap-1 font-semibold ${ok === false ? "text-tier-red" : ok ? "text-green-700" : ""}`}>
        {ok !== undefined && <Icon name={ok ? "check" : "close"} className="h-4 w-4" />}{value}
      </span>
    </div>
  );
}

export function StatusPanel({ onClose }: { onClose: () => void }) {
  const { t, lang } = useI18n();
  const sync = useSync();
  const ready = useQuery({ queryKey: ["ready"], queryFn: api.ready, retry: false });
  const voice = useQuery({ queryKey: ["voice-status"], queryFn: api.voiceStatus, retry: false });
  const link = useQuery({ queryKey: ["linkage-summary"], queryFn: () => api.evidence<{ pairwise_at_auto_link?: { f1: number } }>("linkage/summary"), retry: false });
  const sw = "serviceWorker" in navigator && !!navigator.serviceWorker.controller;
  const asr = voice.data?.asr_order.find((p) => p.configured || p.client_side);
  const last = voice.data?.last?.asr;
  return (
    <Modal title={t("demo.status")} onClose={onClose}>
      <Row label="API" value={ready.isError ? "offline" : ready.data?.ready ? "ready" : "…"} ok={ready.isError ? false : ready.data?.ready} />
      <Row label="Model" value={ready.data?.model_version ?? "—"} />
      <Row label="Linkage F1 (auto-link)" value={link.data?.pairwise_at_auto_link ? link.data.pairwise_at_auto_link.f1.toFixed(3) : "—"} />
      <Row label="Voice (ASR)" value={asr ? `${asr.name}${asr.configured ? "" : " (device)"}` : "—"} />
      {last && <Row label="Last ASR call" value={`${last.provider} · ${last.ms} ms${last.fallback_used ? " · fallback" : ""}`} ok={last.ok} />}
      <Row label="LLM" value={voice.data ? `${voice.data.llm.name}${voice.data.llm.configured ? "" : " (templates only)"}` : "—"} />
      <Row label={t("settings.offline")} value={sw ? (sync.cacheReady ? "yes" : "shell only") : "no service worker"} ok={sw && sync.cacheReady} />
      <Row label={t("sync.now")} value={sync.lastSync ? fmtTime(sync.lastSync, lang) : t("sync.never")} />
      <Row label="Outbox" value={`${sync.pending} pending · ${sync.failed} failed`} />
      <p className="mt-2 text-xs text-slate-500">{t("app.synthetic_short")}</p>
    </Modal>
  );
}
