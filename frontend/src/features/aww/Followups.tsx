// Due and overdue follow-ups. A missed follow-up is re-scheduled by the server; repeated misses escalate.
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Card, ErrorBox, Spinner, fmtDate } from "../../components/ui";
import { api } from "../../lib/api/client";
import type { FollowupRow, Followups as F } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { cachedFetch } from "../../lib/offline/sync";

function Section({ title, rows, tone }: { title: string; rows: FollowupRow[]; tone: string }) {
  const { t, pick, lang } = useI18n();
  return (
    <section>
      <h3 className={`mb-1 font-bold ${tone}`}>{title} ({rows.length})</h3>
      {rows.length === 0 ? <p className="text-sm text-slate-600">{t("followups.none")}</p> : (
        <ul className="space-y-2">
          {rows.map((r) => (
            <li key={r.action.id}>
              <Link to={`/child/${r.child.id}`} className="block rounded-xl bg-white p-3 ring-1 ring-slate-200">
                <div className="flex justify-between gap-2">
                  <span className="font-semibold">{pick(r.child.name_hi, r.child.name_en)}</span>
                  <span className="text-sm text-slate-600">
                    {r.action.overdue_days > 0 ? t("today.overdue", { n: r.action.overdue_days }) : fmtDate(r.action.due, lang)}
                  </span>
                </div>
                <p className="text-sm">{pick(r.action.text_hi, r.action.text_en)}</p>
                {r.action.misses > 0 && <p className="text-xs text-red-800">{r.action.misses}× {pick(r.action.last_reason ? t(`reason.${r.action.last_reason}`) : "", r.action.last_reason ?? "")}</p>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Followups() {
  const { t } = useI18n();
  const q = useQuery({ queryKey: ["followups"], queryFn: () => cachedFetch<F>("followups", api.followups) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const { data, offline } = q.data!;
  return (
    <div className="space-y-4">
      <h2 className="text-xl font-bold">{t("followups.title")}</h2>
      {offline && <Card className="text-sm text-amber-800">{t("today.offline_copy")}</Card>}
      <Section title={t("followups.overdue")} rows={data.overdue} tone="text-red-800" />
      <Section title={t("followups.today")} rows={data.today} tone="text-navy" />
      <Section title={t("followups.upcoming")} rows={data.upcoming} tone="text-slate-700" />
    </div>
  );
}
