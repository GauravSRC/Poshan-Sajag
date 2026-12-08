// One centre: today's list as the worker sees it (with risk %), the register by tier, and the daily capacity.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button, Card, ErrorBox, Spinner, TierBadge } from "../../components/ui";
import { api } from "../../lib/api/client";
import type { TierId } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { useSession } from "../../lib/session";

const ORDER: TierId[] = ["sam", "u6", "check", "mam", "rising", "watch", "ok"];

export default function AwcDetail() {
  const { awc = "" } = useParams();
  const { t, pick } = useI18n();
  const s = useSession();
  const qc = useQueryClient();
  const today = useQuery({ queryKey: ["today", awc], queryFn: () => api.today(awc) });
  const roster = useQuery({ queryKey: ["roster", awc], queryFn: () => api.roster(awc) });
  const [cap, setCap] = useState<number | null>(null);
  const setCapacity = useMutation({
    mutationFn: (n: number) => api.capacity(awc, n),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["today", awc] }); void qc.invalidateQueries({ queryKey: ["sector"] }); },
  });
  if (today.isLoading) return <Spinner />;
  if (today.isError) return <ErrorBox error={today.error} onRetry={() => void today.refetch()} />;
  const d = today.data!;
  const capacity = cap ?? d.capacity;
  const canEdit = s?.user.role === "supervisor" || s?.user.role === "cdpo" || s?.user.role === "admin";
  const byTier = ORDER.map((tier) => ({ tier, rows: (roster.data?.children ?? []).filter((c) => c.tier.tier === tier) })).filter((g) => g.rows.length);
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-bold">{awc} · {pick(d.village_hi, d.village)}</h1>
        <p className="text-sm text-slate-600">{d.date} · {t("app.synthetic_short")}</p>
      </div>
      <Card className="flex flex-wrap items-center gap-3">
        <span className="font-semibold">{t("sup.capacity")}</span>
        <input type="range" min={1} max={15} value={capacity} disabled={!canEdit} onChange={(e) => setCap(Number(e.target.value))} aria-label={t("sup.capacity")} className="flex-1" />
        <span className="w-8 text-center text-xl font-bold">{capacity}</span>
        {canEdit && <Button disabled={setCapacity.isPending || capacity === d.capacity} onClick={() => setCapacity.mutate(capacity)}>{t("common.save")}</Button>}
      </Card>
      <section>
        <h2 className="mb-2 text-lg font-bold">{t("today.title")} ({d.items.length}{d.more ? ` + ${d.more}` : ""})</h2>
        <ol className="space-y-2">
          {d.items.map((it) => (
            <li key={it.child.id}>
              <Link to={`/child/${it.child.id}`} className="flex items-start justify-between gap-2 rounded-xl bg-white p-3 ring-1 ring-slate-200" style={{ borderLeft: `6px solid ${it.tier.color}` }}>
                <span>
                  <b>{it.rank}. {pick(it.child.name_hi, it.child.name_en)}</b>
                  <span className="block text-sm">{pick(it.reason?.hi, it.reason?.en)}</span>
                  <span className="block text-sm text-orange-900">{pick(it.action?.text_hi, it.action?.text_en)}</span>
                </span>
                <span className="text-right">
                  <TierBadge tier={it.tier.tier} label={pick(it.tier.tier_hi, it.tier.tier_en)} size="sm" />
                  {it.risk != null && <span className="block text-xs text-slate-600">{t("child.risk")}: {(it.risk * 100).toFixed(0)}%</span>}
                </span>
              </Link>
            </li>
          ))}
        </ol>
      </section>
      <section>
        <h2 className="mb-2 text-lg font-bold">{t("nav.children")} ({roster.data?.children.length ?? "…"})</h2>
        {byTier.map((g) => (
          <details key={g.tier} className="mb-2 rounded-xl bg-white p-3 ring-1 ring-slate-200" open={g.tier !== "ok"}>
            <summary className="cursor-pointer"><TierBadge tier={g.tier} size="sm" /> <b className="ml-1">{g.rows.length}</b></summary>
            <ul className="mt-2 grid gap-1 sm:grid-cols-2">
              {g.rows.map((c) => (
                <li key={c.child.id}><Link className="text-navy underline" to={`/child/${c.child.id}`}>{pick(c.child.name_hi, c.child.name_en)}</Link>
                  <span className="text-xs text-slate-600"> · {c.child.id}</span></li>
              ))}
            </ul>
          </details>
        ))}
      </section>
    </div>
  );
}
