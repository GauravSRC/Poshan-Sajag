// Record-integrity flags with their evidence. Supervisors record a decision; the worker sees the same flags
// and can explain them. A flag is a reason to look, never an accusation.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button, Card, ErrorBox, Spinner } from "../../components/ui";
import { api } from "../../lib/api/client";
import type { IntegrityFlag } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { useSession } from "../../lib/session";

const STATUS: Record<string, [string, string]> = {
  open: ["खुला", "Open"], field_visit: ["मौके पर जाँच होगी", "Verify in field visit"],
  explained: ["कारण स्पष्ट", "Explained"], confirmed: ["समस्या पुष्ट", "Confirmed issue"], explanation: ["कार्यकर्ता का कारण", "Worker's explanation"],
};

function Evidence({ rows }: { rows: IntegrityFlag["evidence"] }) {
  const cols = Object.keys(rows[0] ?? {});
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead><tr>{cols.map((c) => <th key={c} className="pr-3 font-semibold">{c.replaceAll("_", " ")}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className="pr-3">{String(r[c])}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function FlagCard({ flag, worker }: { flag: IntegrityFlag; worker: boolean }) {
  const { pick } = useI18n();
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const act = useMutation({
    mutationFn: (status: string) => api.reviewFlag(flag.awc, flag.code, status, note.trim() || undefined),
    onSuccess: () => { setNote(""); void qc.invalidateQueries({ queryKey: ["integrity"] }); },
  });
  const label = (s: string) => pick(...(STATUS[s] ?? [s, s]));
  return (
    <Card className={`space-y-2 border-l-4 ${flag.severity === "high" ? "border-tier-red" : "border-amber-500"}`} data-testid={`flag-${flag.key}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-bold">{flag.awc} · {pick(flag.title_hi, flag.title_en)}</p>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold">
          {flag.severity === "high" ? pick("पहले देखें", "Look first") : pick("देखें", "Review")} · {label(flag.status)}
        </span>
      </div>
      <p>{pick(flag.detail_hi, flag.detail_en)}</p>
      <details>
        <summary className="tap flex cursor-pointer items-center text-sm text-navy underline">{pick("आधार दिखाएँ", "Show evidence")}</summary>
        <Evidence rows={flag.evidence} />
      </details>
      {flag.history.map((h, i) => (
        <p key={i} className="text-xs text-slate-600">{h.at.replace("T", " ")} · {h.by} · {label(h.status)}{h.note ? `: ${h.note}` : ""}</p>
      ))}
      <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={280} aria-label={pick("कारण", "Reason")}
        placeholder={pick("कारण लिखें (जैसे तराज़ू खराब)", "Reason (for example, scale broken)")}
        className="w-full rounded-lg border border-slate-300 p-2 text-sm" />
      {worker ? (
        <Button variant="outline" disabled={!note.trim() || act.isPending} onClick={() => act.mutate("explanation")}>{pick("कारण भेजें", "Send explanation")}</Button>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button disabled={act.isPending} onClick={() => act.mutate("field_visit")} data-testid={`visit-${flag.key}`}>{label("field_visit")}</Button>
          <Button variant="outline" disabled={!note.trim() || act.isPending} onClick={() => act.mutate("explained")}>{label("explained")}</Button>
          <Button variant="outline" disabled={act.isPending} onClick={() => act.mutate("confirmed")}>{label("confirmed")}</Button>
        </div>
      )}
      {act.isError && <ErrorBox error={act.error} />}
    </Card>
  );
}

function SpotCheck({ awcs }: { awcs: string[] }) {
  const { pick } = useI18n();
  const qc = useQueryClient();
  const [awc, setAwc] = useState(awcs[0] ?? "");
  const [values, setValues] = useState<Record<string, string>>({});
  const q = useQuery({ queryKey: ["spot", awc], queryFn: () => api.spotList(awc), enabled: !!awc });
  const save = useMutation({
    mutationFn: ({ id, kg }: { id: string; kg: number }) => api.spotRecord(id, kg),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["spot", awc] }),
  });
  if (!awcs.length) return null;
  return (
    <Card className="space-y-2">
      <h3 className="font-bold">{pick("आकस्मिक दोबारा-माप (हर माह 5 बच्चे)", "Random re-measurement (5 children a month)")}</h3>
      <select value={awc} onChange={(e) => setAwc(e.target.value)} className="tap w-full rounded-lg border border-slate-300 p-2" aria-label="AWC">
        {awcs.map((a) => <option key={a}>{a}</option>)}
      </select>
      {q.data?.agreement != null && (
        <p className="text-sm font-semibold">{pick("कार्यकर्ता के माप से मेल", "Agreement with the worker")}: {Math.round(q.data.agreement * 100)}% ({q.data.compared}, ±{q.data.tolerance_kg} kg)</p>
      )}
      {q.data?.children.map((c) => (
        <form key={c.child_id} className="flex items-center gap-2 text-sm" onSubmit={(e) => {
          e.preventDefault();
          const kg = Number(values[c.child_id]);
          if (kg > 0) save.mutate({ id: c.child_id, kg });
        }}>
          <span className="flex-1">{c.child_id}{c.done ? ` · ${c.worker_kg ?? "—"} / ${c.supervisor_kg} kg` : ""}</span>
          <input inputMode="decimal" value={values[c.child_id] ?? ""} onChange={(e) => setValues((v) => ({ ...v, [c.child_id]: e.target.value }))}
            aria-label={`${c.child_id} kg`} placeholder="kg" className="w-20 rounded-lg border border-slate-300 p-2" />
          <Button type="submit" variant="outline" disabled={save.isPending}>✓</Button>
        </form>
      ))}
      {save.isError && <ErrorBox error={save.error} />}
    </Card>
  );
}

export default function IntegrityPanel() {
  const { pick } = useI18n();
  const s = useSession();
  const worker = s?.user.role === "aww";
  const q = useQuery({ queryKey: ["integrity", s?.user.id], queryFn: api.integrity });
  if (q.isLoading) return <Spinner />;
  if (q.isError || !q.data) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  return (
    <div className="space-y-3">
      <h2 className="text-xl font-bold">{worker ? pick("रिकॉर्ड जाँच सूची", "Record review list") : pick("रिकॉर्ड की विश्वसनीयता", "Record integrity")}</h2>
      <p className="text-sm text-slate-600">{pick(q.data.checked.hi, q.data.checked.en)}</p>
      {!q.data.flags.length && <Card><p>{pick("अभी कोई चिन्ह नहीं।", "Nothing to review.")}</p></Card>}
      {q.data.flags.map((f) => <FlagCard key={f.key} flag={f} worker={worker} />)}
      {!worker && <SpotCheck awcs={Object.keys(q.data.peers)} />}
    </div>
  );
}
