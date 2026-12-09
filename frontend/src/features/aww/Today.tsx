// "आज की सूची": up to capacity children, ranked; tier badge (icon + colour + word), one reason, one action, due date.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { Button, Card, ErrorBox, KillBanner, Spinner, TierBadge, fmtDate } from "../../components/ui";
import { api } from "../../lib/api/client";
import type { TodayItem, TodayList } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { cachedFetch } from "../../lib/offline/sync";
import { useSession } from "../../lib/session";
import { speak, stopSpeaking } from "../../lib/voice/speak";

export function useToday(awc: string | null | undefined) {
  return useQuery({
    queryKey: ["today", awc],
    queryFn: () => cachedFetch<TodayList>(`today:${awc}`, () => api.today(awc!)),
    enabled: !!awc,
  });
}

/** What "listen" reads, in the language of the screen: one line (one spoken piece) per child. */
export function listScript(list: TodayList, lang: "hi" | "en" = "hi"): string {
  const n = list.items.length;
  if (lang === "en") {
    return [`Children on today's list: ${n}.`,
      ...list.items.map((i) => `${i.rank}. ${i.child.name_en}, ${i.tier.tier_en}. ${i.action?.text_en ?? i.reason?.en ?? ""}`)].join("\n");
  }
  return [`आज की सूची में ${n} बच्चे हैं।`,
    ...list.items.map((i) => `${i.rank}. ${i.child.name_hi} — ${i.tier.tier_hi}। ${i.action?.text_hi ?? i.reason?.hi ?? ""}`)].join("\n");
}

/** "2026-12-08" -> "8 Dec 2026" */
const longDate = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

function DueChip({ item }: { item: TodayItem }) {
  const { t, lang } = useI18n();
  const a = item.action;
  if (!a) return null;
  if (a.overdue_days > 0) return <span className="rounded bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-800">{t("today.overdue", { n: a.overdue_days })}</span>;
  return <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700">{t("today.due")}: {a.due_today ? t("today.due_today") : fmtDate(a.due, lang)}</span>;
}

export function Today() {
  const { t, pick, lang } = useI18n();
  const s = useSession();
  const reading = useRef(false); // a second tap stops the reading
  useEffect(() => () => { if (reading.current) stopSpeaking(); }, []);
  const q = useToday(s?.user.awc);
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const { data: list, offline } = q.data!;
  return (
    <div className="space-y-3">
      <KillBanner on={list.ai_ranking} />
      <div className="flex items-end justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold">{t("today.title")}</h2>
          <p className="text-sm text-slate-600">
            {pick(list.village_hi, list.village)} · <span className="whitespace-nowrap">{list.awc}</span> ·{" "}
            <span className="whitespace-nowrap" data-testid="list-date">{longDate(list.date)}</span>
          </p>
          {offline && <p className="text-xs font-semibold text-amber-800">{t("today.offline_copy")}</p>}
        </div>
        <Button variant="accent" icon="speaker" onClick={() => {
          if (reading.current) { stopSpeaking(); return; }
          reading.current = true;
          void speak(listScript(list, lang), () => { reading.current = false; });
        }} data-testid="listen">{t("today.listen")}</Button>
      </div>
      {list.items.length === 0 && <Card>{t("today.empty")}</Card>}
      <ol className="space-y-2">
        {list.items.map((it) => (
          <li key={it.child.id}>
            <Link to={`/child/${it.child.id}`} data-testid={`today-${it.child.id}`}
              className="block rounded-2xl bg-white p-3 shadow-sm ring-1 ring-slate-200 active:bg-slate-50"
              style={{ borderLeft: `6px solid ${it.tier.color}` }}>
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-lg font-bold leading-tight">
                    <span className="mr-1 text-slate-600">{it.rank}.</span>{pick(it.child.name_hi, it.child.name_en)}
                  </p>
                  <p className="text-xs text-slate-600">
                    {it.child.age_months !== undefined && t("child.age", { m: Math.floor(it.child.age_months) })}
                    {it.child.sex ? ` · ${it.child.sex === "F" ? (pick("बालिका", "girl")) : pick("बालक", "boy")}` : ""}
                  </p>
                </div>
                <TierBadge tier={it.tier.tier} label={pick(it.tier.tier_hi, it.tier.tier_en)} size="sm" />
              </div>
              {it.reason && <p className="mt-1 text-sm text-slate-800">{pick(it.reason.hi, it.reason.en)}</p>}
              {it.action && (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-accent/10 px-2 py-1 text-sm font-semibold text-orange-900">{pick(it.action.text_hi, it.action.text_en)}</span>
                  <DueChip item={it} />
                </div>
              )}
            </Link>
          </li>
        ))}
      </ol>
      {list.more > 0 && <p className="text-center text-sm text-slate-600">{t("today.more", { n: list.more, cap: list.capacity })}</p>}
    </div>
  );
}
