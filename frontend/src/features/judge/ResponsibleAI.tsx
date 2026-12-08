// Responsible-AI centre: model card, fairness, drift, guardrail results, AI switches, retention and audit log.
// The public parts need no login; switches (admin) and audit/retention (admin, CDPO) need those roles.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorBox } from "../../components/ui";
import { api } from "../../lib/api/client";
import { useI18n } from "../../lib/i18n/i18n";
import { clearDevice } from "../../lib/offline/sync";
import { login, useSession } from "../../lib/session";
import { Load, Section, Table, pct } from "./common";
import Controls from "./Controls";

interface Card { name: string; version: string; intended_use: string[]; out_of_scope: string[]; limitations: string[]; safety: string[]; monitoring: string[]; model: { type: string; features: string[]; not_inputs: string[]; calibration: string } }
interface Fair { note: string; split: string; target_recall_gap: number; findings: Record<string, { recall_by_group: Record<string, number>; recall_gap: number; recall_gap_ci95: number[]; meets_target: boolean; explanation?: string }> }
interface Drift { method: string; note: string; features: { feature: string; psi: number; status: string; seasonal: boolean }[]; non_seasonal_inputs_needing_attention: string[] }
interface Guard { note: string; eval_items: number; runs: { label: string; n: number; passed: number }[] }
interface Retention { note: string; items: { what: string; keep_days: number; eligible: number }[] }

const List = ({ items }: { items: string[] }) => <ul className="list-disc pl-5">{items.map((x) => <li key={x}>{x}</li>)}</ul>;

function Switches() {
  const s = useSession();
  const qc = useQueryClient();
  const flags = useQuery({ queryKey: ["flags", s?.user.id], queryFn: api.flags, enabled: !!s });
  const set = useMutation({ mutationFn: (b: Record<string, boolean>) => api.setFlags(b), onSuccess: () => void qc.invalidateQueries() });
  const reset = useMutation({ mutationFn: async () => { await api.demoReset(); await clearDevice(); }, onSuccess: () => void qc.invalidateQueries() });
  if (!s) return <Button onClick={() => void login("admin", "1234")}>Sign in as demo admin (PIN 1234)</Button>;
  return (
    <>
      {flags.data?.flags.map((f) => (
        <label key={f.key} className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 p-2">
          <span>{f.en} <span className="text-xs text-slate-600">({f.key})</span></span>
          <input type="checkbox" role="switch" className="h-6 w-6" checked={f.value} disabled={s.user.role !== "admin" || set.isPending}
            onChange={(e) => set.mutate({ [f.key]: e.target.checked })} data-testid={`flag-${f.key}`} />
        </label>
      ))}
      {s.user.role !== "admin" && <Button variant="outline" onClick={() => void login("admin", "1234")}>Switch to demo admin to change</Button>}
      {set.isError && <ErrorBox error={set.error} />}
      {s.user.role === "admin" && (
        <Button variant="danger" disabled={reset.isPending} onClick={() => reset.mutate()} data-testid="demo-reset">
          {reset.isPending ? "Resetting…" : reset.isSuccess ? "Demo reset ✓ (reset again)" : "Reset demo data"}
        </Button>
      )}
      {reset.isError && <ErrorBox error={reset.error} />}
    </>
  );
}

function Governance() {
  const s = useSession();
  const allowed = s?.user.role === "admin" || s?.user.role === "cdpo";
  const audit = useQuery({ queryKey: ["audit", s?.user.id], queryFn: () => api.audit("?limit=50"), enabled: allowed });
  const ret = useQuery({ queryKey: ["retention", s?.user.id], queryFn: () => api.evidence<Retention>("privacy/retention"), enabled: allowed });
  if (!allowed) return <Section title="Audit log and retention"><p>Visible to the admin and CDPO roles.</p></Section>;
  return (
    <>
      <Section title="Retention policy (dry run)" note={ret.data?.note}>
        <Table label="retention" head={["What", "Kept (days)", "Eligible now"]} rows={(ret.data?.items ?? []).map((i) => [i.what, i.keep_days, i.eligible])} />
      </Section>
      <Section title="Audit log (last 50)" note="Who read or changed what, when and why.">
        <Table label="audit" head={["When", "Who", "Role", "Did", "What", "Why"]}
          rows={(audit.data?.rows ?? []).map((r) => [String(r.at), String(r.user_id), String(r.role), String(r.verb), `${String(r.entity)} ${String(r.entity_id)}`, String(r.why)])} />
      </Section>
    </>
  );
}

export default function ResponsibleAI() {
  const { pick } = useI18n();
  return (
    <>
      <h1 className="text-2xl font-bold">{pick("ज़िम्मेदार AI केंद्र", "Responsible-AI centre")}</h1>
      <Section title="Principles in force">
        <List items={["WHO safety rules run before any AI score.", "Never a gate: no ration, meal or referral is ever blocked by this system.", "The forecaster abstains when data is too thin or stale.", "Identity is encrypted and removed before any text reaches a language model.", "A person decides uncertain record matches."]} />
      </Section>
      <Section title="AI kill switches and demo reset" note="Switches apply live to every user. Reset discards all changes made during a demo."><Switches /></Section>
      <Load<Card> path="model/card">
        {(m) => (
          <Section title={`Model card — ${m.name}`} note={`${m.version} · ${m.model.type}`}>
            <h3 className="font-semibold">Intended use</h3><List items={m.intended_use} />
            <h3 className="font-semibold">Out of scope</h3><List items={m.out_of_scope} />
            <p><b>Never model inputs:</b> {m.model.not_inputs.join(", ")}</p>
            <p><b>Calibration:</b> {m.model.calibration}</p>
            <h3 className="font-semibold">Limitations</h3><List items={m.limitations} />
            <h3 className="font-semibold">Monitoring</h3><List items={m.monitoring} />
          </Section>
        )}
      </Load>
      <Load<Fair> path="model/fairness">
        {(f) => (
          <Section title="Fairness audit" note={`${f.split} · target recall gap ≤ ${pct(f.target_recall_gap, 0)} · ${f.note}`}>
            {Object.entries(f.findings).map(([k, v]) => (
              <div key={k}>
                <p><b>{k}</b>: recall {Object.entries(v.recall_by_group).map(([g, r]) => `${g} ${pct(r)}`).join(", ")} · gap <b>{pct(v.recall_gap)}</b> (95% CI {pct(v.recall_gap_ci95[0])}–{pct(v.recall_gap_ci95[1])}) — {v.meets_target ? "target met" : <b className="text-tier-red">target not met</b>}</p>
                {v.explanation && <p className="text-xs text-slate-600">{v.explanation}</p>}
              </div>
            ))}
          </Section>
        )}
      </Load>
      <Load<Drift> path="model/drift">
        {(d) => (
          <Section title="Drift" note={`${d.method} · ${d.note}`}>
            <p>Non-seasonal inputs needing attention: <b>{d.non_seasonal_inputs_needing_attention.join(", ") || "none"}</b></p>
            <Table label="drift" head={["Feature", "PSI", "Status", "Seasonal"]} rows={d.features.slice(0, 10).map((x) => [x.feature, x.psi.toFixed(2), x.status, x.seasonal ? "yes" : ""])} />
          </Section>
        )}
      </Load>
      <Load<Guard> path="assistant/guardrails">
        {(g) => (
          <Section title="Assistant guardrail tests" note={`${g.eval_items} cases · ${g.note}`}>
            <Table label="guardrails" head={["Run", "Passed"]} rows={g.runs.map((r) => [r.label, `${r.passed}/${r.n}`])} />
          </Section>
        )}
      </Load>
      <Controls />
      <Governance />
    </>
  );
}
