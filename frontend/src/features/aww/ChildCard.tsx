// Child-360 card: header with linked sources, tier + 60-day risk (word for workers; % for supervisors), WHZ
// sparkline with the −2 line, "क्यों?" (top-3 reasons with source chips), "आज का एक काम" with done / not done,
// and the merged timeline.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ReasonPicker, type MissReason } from "../../components/ReasonPicker";
import { Sparkline } from "../../components/Sparkline";
import { Button, Card, ErrorBox, KillBanner, SourceChip, SpeakButton, Spinner, TierBadge, fmtDate } from "../../components/ui";
import { api, isOfflineError } from "../../lib/api/client";
import type { ActionView, ChildCard, TierId } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { cachedFetch, enqueue, getCached, newClientId } from "../../lib/offline/sync";
import { useSession } from "../../lib/session";
import { AskPanel } from "./AskPanel";

export interface LocalReading { client_id: string; date: string; weight_kg?: number | null; height_cm?: number | null; muac_mm?: number | null; tier: TierId | null; dq: string; whz: number | null }

export function useChildCard(id: string) {
  return useQuery({
    queryKey: ["child", id],
    queryFn: async () => {
      const r = await cachedFetch<ChildCard>(`card:${id}`, () => api.child(id));
      const local = (await getCached<LocalReading[]>(`local:${id}`)) ?? [];
      return { ...r, local };
    },
  });
}

function ActionBox({ action, childId }: { action: ActionView; childId: string }) {
  const { t, pick, lang } = useI18n();
  const qc = useQueryClient();
  const [picker, setPicker] = useState(false);
  const [done, setDone] = useState<null | "done" | "queued">(null);
  const finish = async (status: "done" | "not_done", reason?: MissReason, note?: string) => {
    setPicker(false);
    const body = { status, reason, note, client_id: newClientId() };
    try {
      await api.complete(action.id, body);
      setDone("done");
    } catch (e) {
      if (!isOfflineError(e)) throw e;
      await enqueue({ kind: "action", action_id: action.id, child_id: childId, payload: body, client_id: body.client_id });
      setDone("queued");
    }
    void qc.invalidateQueries({ queryKey: ["child", childId] });
    void qc.invalidateQueries({ queryKey: ["today"] });
    void qc.invalidateQueries({ queryKey: ["followups"] });
  };
  const text = pick(action.text_hi, action.text_en);
  return (
    <Card className="border-l-4 border-accent" data-testid="task">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">{t("child.task")}</p>
          <p className="text-lg font-bold leading-snug">{text}</p>
          <p className="text-sm text-slate-600">
            {t("today.due")}: {action.due_today ? t("today.due_today") : fmtDate(action.due, lang)}
            {action.overdue_days > 0 && <span className="ml-1 font-semibold text-red-800">· {t("today.overdue", { n: action.overdue_days })}</span>}
            {action.with && <> · {action.with}</>}
          </p>
        </div>
        <SpeakButton text={action.text_hi} />
      </div>
      {action.sources.length > 0 && <div className="mt-2 flex flex-wrap gap-1">{action.sources.map((s) => <SourceChip key={s} label={s} />)}</div>}
      {done ? (
        <p className="mt-3 font-semibold text-green-700" role="status">{done === "queued" ? t("measure.queued") : t("measure.saved")}</p>
      ) : (
        <div className="mt-3 grid grid-cols-2 gap-2">
          <Button variant="primary" icon="check" onClick={() => void finish("done")} data-testid="task-done">{t("child.done")}</Button>
          <Button variant="outline" onClick={() => setPicker(true)} data-testid="task-not-done">{t("child.not_done")}</Button>
        </div>
      )}
      {action.queued.length > 0 && (
        <p className="mt-2 text-xs text-slate-600">{t("child.queued")}: {action.queued.map((q) => pick(q.text_hi, q.text_en)).join(" · ")}</p>
      )}
      {picker && <ReasonPicker onClose={() => setPicker(false)} onPick={(r, n) => void finish("not_done", r, n)} />}
    </Card>
  );
}

export function ChildCardPage() {
  const { id = "" } = useParams();
  const { t, pick, lang } = useI18n();
  const s = useSession();
  const q = useChildCard(id);
  const [panel, setPanel] = useState<null | "why" | "what">(null);
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const { data: card, offline, local } = q.data!;
  const { child, assessment: a } = card;
  const isAww = s?.user.role === "aww";
  const latestLocal = local[local.length - 1];
  const riskText = a.risk_word
    ? `${pick(a.risk_word_hi, a.risk_word)}${!isAww && a.risk != null ? ` · ${(a.risk * 100).toFixed(0)}%` : ""}`
    : typeof a.abstain === "object" && a.abstain ? pick(a.abstain.hi, a.abstain.en) : null;
  const sources = [...new Set(a.reasons.slice(0, 3).flatMap((r) => r.sources))];
  const whyQ = lang === "hi" ? `${child.name_hi} इस सूची में क्यों है?` : `Why is ${child.name_en} on the list?`;
  const whatQ = lang === "hi" ? `${child.name_hi} के लिए आज क्या करूँ?` : `What should I do today for ${child.name_en}?`;
  return (
    <div className="space-y-3">
      <KillBanner on={card.ai_ranking} />
      {offline && <p className="text-xs font-semibold text-amber-800">{t("today.offline_copy")}</p>}
      <Card>
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-2xl font-bold leading-tight">{pick(child.name_hi, child.name_en)}</h2>
            <p className="text-sm text-slate-600">
              {child.age_months !== undefined && t("child.age", { m: Math.floor(child.age_months) })} · {child.sex === "F" ? pick("बालिका", "girl") : pick("बालक", "boy")}
              {child.mother ? ` · ${pick("माँ", "mother")}: ${child.mother}` : ""}{child.village_hi ? ` · ${pick(child.village_hi, child.village)}` : ""}
            </p>
            <p className="text-xs text-slate-600">{child.id} · {child.awc}</p>
          </div>
          <TierBadge tier={a.tier} label={pick(a.tier_hi, a.tier_en)} />
        </div>
        <div className="mt-2 flex flex-wrap gap-1" aria-label="Child-360 sources">
          {child.sources.map((src) => <SourceChip key={src.system} label={src.label} />)}
        </div>
        {riskText && (
          <p className="mt-2 text-sm"><span className="text-slate-600">{t("child.risk")}:</span> <b data-testid="risk-word">{riskText}</b></p>
        )}
        {!card.ai_ranking && <p className="mt-1 text-xs text-slate-600">{t("child.ai_off")}</p>}
        {latestLocal && (
          <p className="mt-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-900" data-testid="offline-estimate">
            {latestLocal.date}: {latestLocal.weight_kg ?? "—"} {t("common.kg")}
            {latestLocal.tier && <> · <TierBadge tier={latestLocal.tier} size="sm" /></>} — {t("child.offline_estimate")}
          </p>
        )}
        {card.escalations.some((e) => e.status !== "resolved") && <p className="mt-1 text-sm font-semibold text-tier-red">{t("child.escalated")}</p>}
        {card.handoffs.length > 0 && <p className="mt-1 text-sm text-slate-700">{t("child.handoff")}: {card.handoffs.map((h) => `${h.kind} (${h.status})`).join(", ")}</p>}
      </Card>

      <div className="grid grid-cols-2 gap-2">
        <Button variant={panel === "why" ? "primary" : "outline"} onClick={() => setPanel(panel === "why" ? null : "why")} data-testid="why">{t("child.why")}</Button>
        <Button variant={panel === "what" ? "primary" : "outline"} onClick={() => setPanel(panel === "what" ? null : "what")} data-testid="what">{t("child.what")}</Button>
      </div>
      {panel === "why" && (
        <Card className="space-y-2">
          <ul className="space-y-2">
            {a.reasons.slice(0, 3).map((r) => (
              <li key={r.code} className="flex items-start gap-2">
                <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-accent" />
                <span className="flex-1">
                  <span className="block font-semibold">{pick(r.hi, r.en)}</span>
                  <span className="flex flex-wrap gap-1">{r.sources.map((x) => <SourceChip key={x} label={x} />)}</span>
                </span>
              </li>
            ))}
          </ul>
          {sources.length > 0 && <p className="text-xs text-slate-600">{t("child.sources")}: {sources.join(" · ")}</p>}
          <AskPanel childId={child.id} kind="why" initial={whyQ} />
        </Card>
      )}
      {panel === "what" && <Card><AskPanel childId={child.id} kind="what" initial={whatQ} /></Card>}
      {/* with no panel open, the question box and its voice button are still on screen */}
      {panel === null && <Card><AskPanel key={child.id} childId={child.id} kind="free" /></Card>}

      {card.action ? <ActionBox action={card.action} childId={child.id} /> : (
        <Card>
          <p className="text-xs font-semibold text-slate-600">{t("child.task")}</p>
          <p>{card.routine ? pick(card.routine.text_hi, card.routine.text_en) : t("child.no_task")}</p>
        </Card>
      )}

      {card.pending_readings.length > 0 && (
        <Card className="border-l-4 border-tier-grey">
          <p className="font-semibold">{t("child.pending")}</p>
          {card.pending_readings.map((p) => (
            <Link key={p.id} to={`/child/${child.id}/measure?mid=${p.id}&w=${p.weight_kg ?? ""}`} className="tap flex items-center justify-between text-sm underline">
              {p.date} · {p.weight_kg ?? "—"} {t("common.kg")} · {p.codes.join(", ")}
            </Link>
          ))}
        </Card>
      )}

      {(isAww || s?.user.role === "supervisor") && (
        <Link to={`/child/${child.id}/measure`} className="tap flex items-center justify-center rounded-xl bg-accent px-4 py-3 text-lg font-bold text-white" data-testid="measure">
          {t("child.measure")}
        </Link>
      )}

      <Card>
        <p className="mb-1 font-semibold">{t("child.growth")}</p>
        <Sparkline points={card.growth} label={t("child.growth")} />
      </Card>

      <details className="rounded-2xl bg-white p-4 ring-1 ring-slate-200">
        <summary className="cursor-pointer font-semibold">{t("child.timeline")} ({card.timeline.length})</summary>
        <ol className="mt-2 space-y-1 text-sm">
          {card.timeline.slice(0, 60).map((e, i) => (
            <li key={i} className="flex gap-2 border-b border-slate-100 py-1">
              <span className="w-20 shrink-0 text-slate-600">{e.date}</span>
              <span className="flex-1">{timelineText(e)}</span>
              <SourceChip label={e.source} />
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}

function timelineText(e: ChildCard["timeline"][number]): string {
  const v = (k: string) => (e[k] === null || e[k] === undefined ? "" : String(e[k]));
  switch (e.kind) {
    case "measurement": return `${v("weight_kg")} kg${e.height_cm ? ` · ${v("height_cm")} cm` : ""}${e.whz !== null && e.whz !== undefined ? ` · WHZ ${Number(e.whz).toFixed(1)}` : ""}${e.dq && e.dq !== "ok" ? ` · DQ ${v("dq")}` : ""}`;
    case "thr": return e.collected ? "THR ✓" : "THR ✗";
    case "action_created": return `+ ${v("rule_id")}`;
    case "appetite_test": return `Appetite test: ${v("result") || "—"}`;
    case "illness": return `Illness: ${v("illness")}`;
    case "vaccine": return `Vaccine ${e.given ? "✓" : "✗"}${e.due ? ` (due ${v("due")})` : ""}`;
    default: return [e.kind.replace(/_/g, " "), e.rule_id, e.reason, v("detail"), v("result")].filter(Boolean).join(" · ");
  }
}
