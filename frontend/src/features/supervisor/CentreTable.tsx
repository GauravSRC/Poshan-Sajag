import { Link } from "react-router-dom";
import type { CentreRow } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";

export function CentreTable({ centres, showSector = false }: { centres: CentreRow[]; showSector?: boolean }) {
  const { t, pick } = useI18n();
  return (
    <div className="overflow-x-auto rounded-2xl bg-white ring-1 ring-slate-200">
      <table className="w-full text-sm" data-testid="centre-table">
        <thead className="bg-slate-50 text-left text-xs text-slate-600">
          <tr>
            <th className="p-2">AWC</th>{showSector && <th className="p-2">Sector</th>}
            <th className="p-2 text-right">{t("sup.children")}</th>
            <th className="p-2 text-right">{t("sup.open_sam")}</th>
            <th className="p-2 text-right">{t("sup.overdue")}</th>
            <th className="p-2 text-right">{t("sup.due_today")}</th>
            <th className="p-2 text-right">{t("sup.dq")}</th>
            <th className="p-2 text-right">{t("sup.capacity")}</th>
            <th className="p-2">{t("sup.flags")}</th>
          </tr>
        </thead>
        <tbody>
          {centres.map((c) => (
            <tr key={c.awc} className="border-t border-slate-100 hover:bg-slate-50" data-testid={`centre-${c.awc}`}>
              <td className="p-2"><Link className="font-semibold text-navy underline" to={`/awc/${c.awc}`}>{c.awc}</Link>
                <span className="block text-xs text-slate-500">{pick(c.village_hi, c.village)}</span></td>
              {showSector && <td className="p-2">{c.sector}</td>}
              <td className="p-2 text-right">{c.children}</td>
              <td className={`p-2 text-right font-semibold ${c.open_sam ? "text-tier-red" : ""}`}>{c.open_sam}</td>
              <td className={`p-2 text-right ${c.overdue > 3 ? "font-semibold text-orange-800" : ""}`}>{c.overdue}</td>
              <td className="p-2 text-right">{c.due_today}</td>
              <td className={`p-2 text-right ${(c.dq_score ?? 100) < 85 ? "font-semibold text-tier-red" : ""}`}>{c.dq_score === null ? "—" : `${c.dq_score.toFixed(0)}%`}</td>
              <td className="p-2 text-right">{c.capacity}</td>
              <td className="p-2">
                <div className="flex flex-wrap gap-1">
                  {c.flags.filter((f) => !/open SAM|overdue/.test(f.en)).map((f) => (
                    <span key={f.code} className="rounded bg-amber-100 px-1.5 py-0.5 text-xs text-amber-900">{pick(f.hi, f.en)}</span>
                  ))}
                  {c.escalations_open > 0 && <span className="rounded bg-red-100 px-1.5 py-0.5 text-xs text-red-800">{t("nav.escalations")}: {c.escalations_open}</span>}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
