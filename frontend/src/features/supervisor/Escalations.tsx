// Escalation queue: acknowledge / resolve (with an optional note). Every change is audited server-side.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, Card, ErrorBox, Spinner } from "../../components/ui";
import { api } from "../../lib/api/client";
import type { EscalationView } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";

export function EscalationList({ items, actions = false }: { items: EscalationView[]; actions?: boolean }) {
  const { t, pick } = useI18n();
  const qc = useQueryClient();
  const [note, setNote] = useState<Record<number, string>>({});
  const m = useMutation({
    mutationFn: ({ id, op }: { id: number; op: "ack" | "resolve" }) => (op === "ack" ? api.ack(id, note[id]) : api.resolve(id, note[id])),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["escalations"] }); void qc.invalidateQueries({ queryKey: ["sector"] }); },
  });
  if (!items.length) return <p className="text-sm text-slate-500">{t("followups.none")}</p>;
  return (
    <ul className="space-y-2">
      {items.map((e) => (
        <li key={e.id} data-testid={`esc-${e.id}`}>
          <Card className={`p-3 ${e.status === "open" ? "border-l-4 border-tier-red" : e.status === "ack" ? "border-l-4 border-amber-500" : "opacity-70"}`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="font-semibold">{pick(e.label_hi, e.label_en)}</p>
                <p className="text-sm text-slate-600">
                  <Link className="text-navy underline" to={`/child/${e.child_id}`}>{pick(e.name_hi ?? "", e.name_en ?? "") || e.child_id}</Link>
                  {" "}· {e.awc} · {e.age_hours.toFixed(0)} h · → {e.to_roles.join(", ")}
                </p>
                {e.note && <p className="text-xs text-slate-500">“{e.note}”</p>}
              </div>
              <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold uppercase">{e.status}</span>
            </div>
            {actions && e.status !== "resolved" && (
              <div className="mt-2 flex flex-wrap gap-2">
                <input className="min-w-0 flex-1 rounded-lg border border-slate-300 p-2 text-sm" placeholder={t("reason.note")} maxLength={280}
                  value={note[e.id] ?? ""} onChange={(ev) => setNote({ ...note, [e.id]: ev.target.value })} />
                {e.status === "open" && <Button variant="outline" disabled={m.isPending} onClick={() => m.mutate({ id: e.id, op: "ack" })}>{t("sup.ack")}</Button>}
                <Button disabled={m.isPending} onClick={() => m.mutate({ id: e.id, op: "resolve" })}>{t("sup.resolve")}</Button>
              </div>
            )}
          </Card>
        </li>
      ))}
    </ul>
  );
}

export default function Escalations() {
  const { t } = useI18n();
  const [all, setAll] = useState(false);
  const q = useQuery({ queryKey: ["escalations", all], queryFn: () => api.escalations(all) });
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">{t("sup.escalations")}</h1>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} className="h-5 w-5" /> resolved</label>
      </div>
      {q.isLoading ? <Spinner /> : q.isError ? <ErrorBox error={q.error} /> : <EscalationList items={q.data!.escalations} actions />}
    </div>
  );
}
