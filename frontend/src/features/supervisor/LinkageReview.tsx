// Linkage review: pairs between the auto-link and reject thresholds are decided by a person.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, ErrorBox, Spinner } from "../../components/ui";
import { api } from "../../lib/api/client";
import type { LinkCard, LinkSide } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";

const FIELDS: [keyof LinkSide, string, string][] = [
  ["given_norm", "नाम", "Name"], ["dob", "जन्म तिथि", "Date of birth"], ["sex", "लिंग", "Sex"],
  ["mother_norm", "माँ", "Mother"], ["father_norm", "पिता", "Father"], ["awc", "AWC", "AWC"],
];
const AGREE: Record<string, string> = { given_norm: "given_name", dob: "dob", sex: "sex", mother_norm: "household", father_norm: "household", awc: "awc" };
const tone = (a?: string) => (a === "same" ? "bg-green-100 text-green-900" : a === "similar" ? "bg-amber-100 text-amber-900" : a ? "bg-red-100 text-red-900" : "");

function Pair({ c }: { c: LinkCard }) {
  const { pick, t } = useI18n();
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: (d: "same" | "different" | "skip") => api.decide(c.card_id, d),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["linkage"] }),
  });
  return (
    <Card data-testid={`pair-${c.card_id}`}>
      <div className="flex items-center justify-between">
        <p className="text-lg font-bold">{pick(c.question_hi, c.question_en)}</p>
        <span className="text-sm text-slate-600">{c.card_id} · {c.awc} · p = {c.probability.toFixed(2)}</span>
      </div>
      <table className="mt-2 w-full text-sm">
        <thead><tr className="text-left text-xs text-slate-600"><th /><th className="p-1">{c.left.source_label} · {c.left.src_id}</th><th className="p-1">{c.right.source_label} · {c.right.src_id}</th></tr></thead>
        <tbody>
          {FIELDS.map(([k, hi, en]) => (
            <tr key={k} className="border-t border-slate-100">
              <td className="p-1 text-slate-600">{pick(hi, en)}</td>
              <td className={`p-1 ${tone(c.agreements[AGREE[k]!])}`}>{String(c.left[k] ?? "—")}</td>
              <td className={`p-1 ${tone(c.agreements[AGREE[k]!])}`}>{String(c.right[k] ?? "—")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 grid grid-cols-3 gap-2">
        <Button disabled={m.isPending} onClick={() => m.mutate("same")}>{t("sup.same")}</Button>
        <Button variant="outline" disabled={m.isPending} onClick={() => m.mutate("different")}>{t("sup.different")}</Button>
        <Button variant="ghost" disabled={m.isPending} onClick={() => m.mutate("skip")}>{t("sup.skip")}</Button>
      </div>
    </Card>
  );
}

export default function LinkageReview() {
  const { t } = useI18n();
  const q = useQuery({ queryKey: ["linkage"], queryFn: api.linkage });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data!;
  return (
    <div className="space-y-3">
      <h1 className="text-2xl font-bold">{t("sup.linkage")} ({d.pending.length})</h1>
      <p className="text-sm text-slate-600">{t("app.synthetic_short")} · Fellegi–Sunter match probability; names shown normalised.</p>
      {d.pending.map((c) => <Pair key={c.card_id} c={c} />)}
      {d.decided.length > 0 && (
        <details className="rounded-2xl bg-white p-3 ring-1 ring-slate-200">
          <summary className="cursor-pointer font-semibold">✓ {d.decided.length}</summary>
          <ul className="mt-2 text-sm">{d.decided.map((c) => <li key={c.card_id}>{c.card_id} · {c.decision} · {c.by}</li>)}</ul>
        </details>
      )}
    </div>
  );
}
