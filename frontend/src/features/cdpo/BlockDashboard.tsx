// CDPO: block KPIs, Sambhav-style weekly report card, sectors, map and the centre table.
import { useQuery } from "@tanstack/react-query";
import { CentreMap } from "../../components/CentreMap";
import { Card, ErrorBox, KillBanner, Spinner, Stat } from "../../components/ui";
import { api } from "../../lib/api/client";
import type { BlockDashboard as BD } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { useSession } from "../../lib/session";
import { CentreTable } from "../supervisor/CentreTable";

const KPI: [string, string, string, ("red" | "orange" | "green")?][] = [
  ["children", "बच्चे", "Children"], ["measured_30d_pct", "30 दिन में मापे (%)", "Measured in 30 days (%)"],
  ["sam_pct", "SAM (%)", "SAM (%)", "red"], ["mam_pct", "MAM (%)", "MAM (%)", "orange"], ["stunting_pct", "ठिगनापन (%)", "Stunting (%)"],
  ["open_sam", "खुले SAM", "Open SAM", "red"], ["overdue", "देर से", "Overdue", "orange"], ["escalations_open", "एस्केलेशन", "Escalations"],
  ["referrals_pending", "रेफ़रल बाकी", "Referrals pending"], ["followup_completion_pct", "फ़ॉलो-अप पूरे (%)", "Follow-ups completed (%)"],
  ["dq_score_mean", "डेटा गुणवत्ता (%)", "Data quality (%)"],
];

function ReportCard({ rows }: { rows: BD["report_card"] }) {
  const { pick } = useI18n();
  const max = Math.max(1, ...rows.map((r) => r.measurements));
  const cols = Object.keys(rows[0] ?? {}).filter((k) => k !== "week_start");
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm" data-testid="report-card">
        <thead className="text-left text-xs text-slate-600">
          <tr><th className="p-1">{pick("सप्ताह", "Week")}</th>{cols.map((c) => <th key={c} className="p-1 text-right">{c.replace(/_/g, " ")}</th>)}<th className="p-1" /></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.week_start} className="border-t border-slate-100">
              <td className="p-1">{r.week_start}</td>
              {cols.map((c) => <td key={c} className="p-1 text-right">{String(r[c])}</td>)}
              <td className="w-1/4 p-1"><div className="h-2 rounded bg-navy" style={{ width: `${(r.measurements / max) * 100}%` }} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function BlockDashboard() {
  const { t, pick } = useI18n();
  const s = useSession();
  const block = s?.user.block ?? "BLK-01";
  const q = useQuery({ queryKey: ["block", block], queryFn: () => api.block(block) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data!;
  return (
    <div className="space-y-4">
      <KillBanner on={d.ai_ranking} />
      <div>
        <h1 className="text-2xl font-bold">{t("cdpo.title")} · {d.block}</h1>
        <p className="text-sm text-slate-600">{d.date} · {d.note}</p>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
        {KPI.filter(([k]) => k in d.kpis).map(([k, hi, en, tone]) => <Stat key={k} label={pick(hi, en)} value={d.kpis[k]!} tone={tone} />)}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="mb-2 text-lg font-bold">{t("cdpo.report")}</h2>
          <ReportCard rows={d.report_card} />
        </Card>
        <section>
          <h2 className="mb-2 text-lg font-bold">{t("sup.map")}</h2>
          <CentreMap centres={d.centres} height={300} />
        </section>
      </div>
      <Card>
        <h2 className="mb-2 text-lg font-bold">Sectors</h2>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-600"><tr><th className="p-1">Sector</th><th className="p-1 text-right">{t("sup.centres")}</th><th className="p-1 text-right">{t("sup.children")}</th><th className="p-1 text-right">{t("sup.open_sam")}</th><th className="p-1 text-right">{t("sup.overdue")}</th><th className="p-1 text-right">{t("sup.escalations")}</th><th className="p-1 text-right">{t("sup.dq")}</th></tr></thead>
          <tbody>
            {d.sectors.map((x) => (
              <tr key={x.sector} className="border-t border-slate-100">
                <td className="p-1 font-semibold">{x.sector}</td><td className="p-1 text-right">{x.centres}</td><td className="p-1 text-right">{x.children}</td>
                <td className="p-1 text-right">{x.open_sam}</td><td className="p-1 text-right">{x.overdue}</td><td className="p-1 text-right">{x.escalations_open}</td>
                <td className="p-1 text-right">{x.dq_score_mean.toFixed(0)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <CentreTable centres={d.centres} showSector />
    </div>
  );
}
