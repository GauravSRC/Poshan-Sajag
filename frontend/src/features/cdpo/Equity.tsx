// Equity monitor: share flagged and SAM/MAM share by sex and by (synthetic) social group.
import { useQuery } from "@tanstack/react-query";
import { Card, ErrorBox, Spinner } from "../../components/ui";
import { api } from "../../lib/api/client";
import type { EquityRow } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { useSession } from "../../lib/session";

function Bars({ title, rows }: { title: string; rows: EquityRow[] }) {
  const max = Math.max(1, ...rows.flatMap((r) => [r.flagged_pct, r.sam_mam_pct]));
  return (
    <Card>
      <h2 className="mb-2 text-lg font-bold">{title}</h2>
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-slate-600"><tr><th className="p-1">Group</th><th className="p-1 text-right">n</th><th className="p-1">Flagged % / SAM+MAM %</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.group} className="border-t border-slate-100">
              <td className="p-1 font-semibold">{r.group}</td>
              <td className="p-1 text-right">{r.children}</td>
              <td className="p-1">
                <div className="flex items-center gap-2"><div className="h-3 rounded bg-navy" style={{ width: `${(r.flagged_pct / max) * 70}%` }} /><span>{r.flagged_pct}%</span></div>
                <div className="mt-1 flex items-center gap-2"><div className="h-3 rounded bg-accent" style={{ width: `${(r.sam_mam_pct / max) * 70}%` }} /><span>{r.sam_mam_pct}%</span></div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

export default function Equity() {
  const { t, pick } = useI18n();
  const s = useSession();
  const block = s?.user.block ?? "BLK-01";
  const q = useQuery({ queryKey: ["block", block], queryFn: () => api.block(block) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const e = q.data!.equity;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">{t("cdpo.equity")}</h1>
      <p className="text-sm text-slate-600">{e.note}</p>
      <div className="flex gap-3 text-xs"><span className="flex items-center gap-1"><span className="h-3 w-3 rounded bg-navy" />{pick("सूची में (flagged)", "Flagged")}</span><span className="flex items-center gap-1"><span className="h-3 w-3 rounded bg-accent" />SAM + MAM</span></div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Bars title={pick("लिंग", "Sex")} rows={e.sex} />
        <Bars title={pick("सामाजिक समूह (सिंथेटिक)", "Social group (synthetic)")} rows={e.social_group} />
      </div>
    </div>
  );
}
