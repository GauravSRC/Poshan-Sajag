// Design system: navy app bar, orange accent, cards, 44 px tap targets, tiers always icon + colour + word.
import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import type { TierId } from "../lib/api/types";
import { ApiError } from "../lib/api/client";
import { useI18n } from "../lib/i18n/i18n";
import { speak, stopSpeaking } from "../lib/voice/speak";

const PATHS: Record<string, string> = {
  alert: "M12 3 2 20h20L12 3zm0 6v5m0 3v.5",
  "arrow-up": "M12 19V5m-6 6 6-6 6 6",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  ruler: "M3 17 17 3l4 4L7 21l-4-4zm4-4 2 2m1-5 2 2m1-5 2 2",
  check: "M4 12l5 5L20 6",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zm-7 9a7 7 0 0 0 14 0M12 19v3",
  speaker: "M4 9v6h4l5 4V5L8 9H4zm12 0a4 4 0 0 1 0 6m2-9a8 8 0 0 1 0 12",
  back: "M15 5l-7 7 7 7",
  close: "M6 6l12 12M18 6 6 18",
  cloud: "M7 18h10a4 4 0 0 0 0-8 6 6 0 0 0-11.5 2A3 3 0 0 0 7 18z",
  "cloud-off": "M3 3l18 18M7 18h10m2.6-1.6A4 4 0 0 0 17 10a6 6 0 0 0-8.3-5.3M5.6 9.3A3 3 0 0 0 7 18",
  sync: "M4 12a8 8 0 0 1 14-5.3L20 9m0-5v5h-5m5 3a8 8 0 0 1-14 5.3L4 15m0 5v-5h5",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  calendar: "M4 6h16v14H4zM4 10h16M8 3v4m8-4v4",
  settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm8-3 2-1-2-4-2 1-2-1-1-2h-4l-1 2-2 1-2-1-2 4 2 1v2l-2 1 2 4 2-1 2 1 1 2h4l1-2 2-1 2 1 2-4-2-1z",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm0 8v5m0-8v.5",
  map: "M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zm0 0v14m6-12v14",
  users: "M16 20v-2a4 4 0 0 0-8 0v2m4-8a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm8 8v-2a3 3 0 0 0-3-3m1-9a3 3 0 0 1 0 6",
  keypad: "M5 4h3v3H5zm5.5 0h3v3h-3zM16 4h3v3h-3zM5 10h3v3H5zm5.5 0h3v3h-3zM16 10h3v3h-3zM5 16h3v3H5zm5.5 0h3v3h-3zM16 16h3v3h-3z",
  play: "M7 4v16l13-8L7 4z",
};

export function Icon({ name, className = "h-5 w-5", label }: { name: string; className?: string; label?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={2}
      strokeLinecap="round" strokeLinejoin="round" role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <path d={PATHS[name] ?? PATHS.info} />
    </svg>
  );
}

/** Text colours chosen for WCAG AA on white (the tier hex is used for the fill / border). */
export const TIER_STYLE: Record<TierId, { bg: string; fg: string; icon: string }> = {
  sam: { bg: "#d03b3b", fg: "#ffffff", icon: "alert" },
  u6: { bg: "#d03b3b", fg: "#ffffff", icon: "alert" },
  mam: { bg: "#ec835a", fg: "#3b1405", icon: "arrow-up" },
  rising: { bg: "#ec835a", fg: "#3b1405", icon: "arrow-up" },
  watch: { bg: "#fab219", fg: "#3b2a00", icon: "eye" },
  check: { bg: "#6b7280", fg: "#ffffff", icon: "ruler" },
  ok: { bg: "#0ca30c", fg: "#ffffff", icon: "check" },
};

export function TierBadge({ tier, label, size = "md" }: { tier: TierId; label?: string; size?: "sm" | "md" }) {
  const { t } = useI18n();
  const s = TIER_STYLE[tier] ?? TIER_STYLE.check;
  const word = label ?? t(`tier.${tier}`);
  return (
    <span className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full font-semibold ${size === "sm" ? "px-2 py-0.5 text-xs" : "px-3 py-1 text-sm"}`}
      style={{ background: s.bg, color: s.fg }} data-tier={tier}>
      <Icon name={s.icon} className={size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4"} />
      {word}
    </span>
  );
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "accent" | "ghost" | "danger" | "outline"; icon?: string };
export function Button({ variant = "primary", icon, className = "", children, ...rest }: BtnProps) {
  const v = {
    primary: "bg-navy text-white hover:bg-navy-dark",
    accent: "bg-accent text-white hover:brightness-95",
    ghost: "bg-transparent text-navy hover:bg-slate-100",
    danger: "bg-tier-red text-white",
    outline: "border-2 border-navy bg-white text-navy",
  }[variant];
  return (
    <button type="button" className={`tap inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 font-semibold disabled:opacity-50 ${v} ${className}`} {...rest}>
      {icon && <Icon name={icon} />}
      {children}
    </button>
  );
}

export function Card({ children, className = "", ...rest }: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return <div className={`rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200 ${className}`} {...rest}>{children}</div>;
}

export function Spinner({ label }: { label?: string }) {
  const { t } = useI18n();
  return (
    <div className="flex items-center gap-2 p-4 text-slate-600" role="status">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-navy border-t-transparent" />
      {label ?? t("common.loading")}
    </div>
  );
}

const STARTING = "Server is starting, retrying… / सर्वर शुरू हो रहा है";
const RETRY_MS = 5000;
const RETRY_FOR_MS = 180_000;
// kept outside the card: it is unmounted while a retry is in flight
let outage = { since: 0, seen: 0 };

/** The API cannot be reached, or says it is still starting (not the demo's "API offline" switch). */
export function isWarmingUp(e: unknown): boolean {
  if (navigator.onLine === false) return false;
  if (e instanceof ApiError) return e.status === 502 || (e.status === 503 && /starting/i.test(e.message));
  return e instanceof TypeError && /fetch|network|load failed/i.test(e.message);
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useI18n();
  const msg = error instanceof Error ? error.message : String(error);
  const [gaveUp, setGaveUp] = useState(false);
  const warming = !!onRetry && !gaveUp && isWarmingUp(error);
  const retry = useRef(onRetry);
  useEffect(() => { retry.current = onRetry; });
  useEffect(() => {
    if (!warming) return;
    const now = Date.now();
    if (now - outage.seen > 60_000) outage = { since: now, seen: now }; // a new outage
    outage.seen = now;
    const timer = setTimeout(() => {
      outage.seen = Date.now();
      if (outage.seen - outage.since >= RETRY_FOR_MS) setGaveUp(true);
      else retry.current?.();
    }, RETRY_MS);
    return () => clearTimeout(timer);
  }, [warming, error]);
  return (
    <Card className="border-l-4 border-tier-red" role="alert">
      <p className="font-semibold">{warming ? STARTING : t("common.error")}</p>
      {!warming && <p className="text-sm text-slate-600">{msg}</p>}
      {onRetry && <Button variant="outline" className="mt-2" onClick={onRetry}>{t("common.retry")}</Button>}
    </Card>
  );
}

export function SyntheticBanner() {
  const { t } = useI18n();
  return (
    <div className="bg-amber-100 px-3 py-1 text-center text-xs font-semibold text-amber-900" data-testid="synthetic-banner">
      {t("app.synthetic")}
    </div>
  );
}

export function KillBanner({ on }: { on: boolean }) {
  const { t } = useI18n();
  if (on) return null;
  return <div className="bg-slate-800 px-3 py-2 text-sm text-white" role="status">{t("banner.kill")}</div>;
}

export function SpeakButton({ text, label, className = "" }: { text: string; label?: string; className?: string }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const playing = useRef(false); // a second tap stops the reading
  return (
    <button type="button" aria-label={label ?? t("common.speak")} title={label ?? t("common.speak")}
      className={`tap inline-flex items-center justify-center rounded-full text-navy hover:bg-slate-100 ${busy ? "animate-pulse" : ""} ${className}`}
      onClick={async (e) => {
        e.stopPropagation(); e.preventDefault();
        if (busy || playing.current) { stopSpeaking(); setBusy(false); return; }
        setBusy(true);
        playing.current = true;
        try { await speak(text, () => { playing.current = false; }); } finally { setBusy(false); }
      }}>
      <Icon name="speaker" className="h-6 w-6" />
    </button>
  );
}

export function SourceChip({ label }: { label: string }) {
  return <span className="inline-block rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700 ring-1 ring-slate-200">{label}</span>;
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: "red" | "orange" | "green" }) {
  const c = tone === "red" ? "text-tier-red" : tone === "orange" ? "text-orange-700" : tone === "green" ? "text-green-700" : "text-navy";
  return (
    <Card className="p-3">
      <p className="text-xs text-slate-600">{label}</p>
      <p className={`text-2xl font-bold ${c}`}>{value}</p>
      {hint && <p className="text-xs text-slate-600">{hint}</p>}
    </Card>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 sm:items-center" role="dialog" aria-modal="true" aria-label={title}
      onClick={onClose}>
      <div className="max-h-[90vh] w-full max-w-md overflow-y-auto rounded-t-2xl bg-white p-4 sm:rounded-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-lg font-bold">{title}</h2>
          <button type="button" className="tap" aria-label={t("common.close")} onClick={onClose}><Icon name="close" /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export const fmtDate = (iso: string, lang: string): string => {
  const d = new Date(iso.length <= 10 ? `${iso}T00:00:00` : iso);
  return d.toLocaleDateString(lang === "hi" ? "hi-IN" : "en-IN", { day: "numeric", month: "short" });
};
export const fmtTime = (iso: string, lang: string): string =>
  new Date(iso).toLocaleTimeString(lang === "hi" ? "hi-IN" : "en-IN", { hour: "numeric", minute: "2-digit" });
