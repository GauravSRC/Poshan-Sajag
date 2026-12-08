// "ऑफ़लाइन · 7:40 पर सिंक" · "2 बदलाव भेजने बाकी"
import { useI18n } from "../lib/i18n/i18n";
import { flush, useSync } from "../lib/offline/sync";
import { Icon, fmtTime } from "./ui";

export function SyncStatus({ compact = false }: { compact?: boolean }) {
  const { t, lang } = useI18n();
  const s = useSync();
  const when = s.lastSync ? t("sync.last", { t: fmtTime(s.lastSync, lang) }) : t("sync.never");
  return (
    <button type="button" onClick={() => void flush()} data-testid="sync-status"
      className={`tap flex items-center gap-2 rounded-lg px-2 text-left text-xs ${s.online ? "text-white/90" : "text-amber-200"}`}
      aria-label={`${s.online ? t("sync.online") : t("sync.offline")} · ${when}${s.pending ? ` · ${t("sync.pending", { n: s.pending })}` : ""}`}>
      <Icon name={s.syncing ? "sync" : s.online ? "cloud" : "cloud-off"} className={`h-5 w-5 ${s.syncing ? "animate-spin" : ""}`} />
      <span className="leading-tight">
        <span className="block font-semibold">{s.syncing ? t("sync.syncing") : `${s.online ? t("sync.online") : t("sync.offline")}${compact ? "" : ` · ${when}`}`}</span>
        {s.pending > 0 && <span className="block">{t("sync.pending", { n: s.pending })}</span>}
        {s.failed > 0 && <span className="block text-red-200">{t("sync.failed", { n: s.failed })}</span>}
      </span>
    </button>
  );
}
