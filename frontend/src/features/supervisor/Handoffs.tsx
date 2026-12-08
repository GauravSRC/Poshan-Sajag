// ANM/ASHA hand-off queue (read-only in the prototype) with the eKavach ServiceRequest stub.
import { useQuery } from "@tanstack/react-query";
import { Card, ErrorBox, Spinner } from "../../components/ui";
import { api } from "../../lib/api/client";
import { useI18n } from "../../lib/i18n/i18n";

interface Handoff { id: number; child_id: string; name_hi?: string; name_en?: string; awc: string; kind: string; status: string; created_at: string; age_hours: number; ekavach_stub?: Record<string, unknown> }

export default function Handoffs() {
  const { t, pick } = useI18n();
  const q = useQuery({ queryKey: ["handoffs"], queryFn: api.handoffs });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const rows = q.data!.handoffs as unknown as Handoff[];
  return (
    <div className="space-y-3">
      <h1 className="text-2xl font-bold">{t("sup.handoffs")} ({rows.length})</h1>
      <p className="text-sm text-slate-600">{t("app.synthetic_short")} · eKavach hand-off is a stub (FHIR-style ServiceRequest preview).</p>
      {rows.map((h) => (
        <Card key={h.id} className={h.age_hours > 48 ? "border-l-4 border-tier-red" : ""}>
          <div className="flex flex-wrap justify-between gap-2">
            <p className="font-semibold">{pick(h.name_hi, h.name_en) || h.child_id} · {h.awc}</p>
            <span className="text-sm text-slate-600">{h.kind} · {h.status} · {h.age_hours.toFixed(0)} h</span>
          </div>
          {h.ekavach_stub && (
            <details className="mt-1 text-xs">
              <summary className="cursor-pointer text-navy">eKavach</summary>
              <pre className="mt-1 overflow-x-auto rounded bg-slate-50 p-2">{JSON.stringify(h.ekavach_stub, null, 2)}</pre>
            </details>
          )}
        </Card>
      ))}
    </div>
  );
}
