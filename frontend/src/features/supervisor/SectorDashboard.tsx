// Mukhya Sevika: centre table (open SAM, overdue, DQ score, flags), escalations summary, map.
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { CentreMap } from "../../components/CentreMap";
import { ErrorBox, KillBanner, Spinner, Stat } from "../../components/ui";
import { api } from "../../lib/api/client";
import { useI18n } from "../../lib/i18n/i18n";
import { useSession } from "../../lib/session";
import { CentreTable } from "./CentreTable";
import { EscalationList } from "./Escalations";

export default function SectorDashboard() {
  const { t } = useI18n();
  const s = useSession();
  const [sp, setSp] = useSearchParams();
  const sector = sp.get("s") ?? s?.user.sector ?? "SEC-3";
  const q = useQuery({ queryKey: ["sector", sector], queryFn: () => api.sector(sector) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data!;
  return (
    <div className="space-y-4">
      <KillBanner on={d.ai_ranking} />
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold">{t("sup.title")} · {d.sector}</h1>
          <p className="text-sm text-slate-600">{d.date} · {t("app.synthetic_short")}</p>
        </div>
        {!s?.user.sector && (
          <div className="flex gap-1">
            {["SEC-3", "SEC-4"].map((x) => (
              <button key={x} type="button" onClick={() => setSp({ s: x })} className={`tap rounded-lg px-3 text-sm ${x === sector ? "bg-navy text-white" : "bg-white ring-1 ring-slate-300"}`}>{x}</button>
            ))}
          </div>
        )}
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <Stat label={t("sup.children")} value={d.totals.children} />
        <Stat label={t("sup.open_sam")} value={d.totals.open_sam} tone="red" />
        <Stat label={t("sup.overdue")} value={d.totals.overdue} tone="orange" />
        <Stat label={t("sup.due_today")} value={d.totals.due_today} />
        <Stat label={t("sup.escalations")} value={d.totals.escalations_open} tone={d.totals.escalations_open ? "red" : undefined} />
        <Stat label={t("sup.dq")} value={`${d.totals.dq_score_mean.toFixed(0)}%`} />
      </div>
      <CentreTable centres={d.centres} />
      <div className="grid gap-4 lg:grid-cols-2">
        <section>
          <h2 className="mb-2 text-lg font-bold">{t("sup.map")}</h2>
          <CentreMap centres={d.centres} />
        </section>
        <section>
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-lg font-bold">{t("sup.escalations")}</h2>
            <Link to="/sector/escalations" className="text-sm text-navy underline">→</Link>
          </div>
          <EscalationList items={d.escalations.slice(0, 6)} />
          <p className="mt-2 text-sm text-slate-600">
            {t("sup.linkage")}: <Link className="text-navy underline" to="/sector/linkage">{d.totals.link_reviews}</Link> · {t("sup.handoffs")}: <Link className="text-navy underline" to="/handoffs">{d.handoffs_pending}</Link>
          </p>
        </section>
      </div>
    </div>
  );
}
