// Evidence hub: one live card per judging criterion, read from GET /evidence (committed artifacts).
import { Link } from "react-router-dom";
import { useI18n } from "../../lib/i18n/i18n";
import { Load, Section, Table, pct } from "./common";

interface Lead { median_lead_days: number; pct_flagged_ge30d: number; pct_flagged_before_onset: number }
interface Snap { auroc: number; auprc: number; ece_15: number }
interface Bundle {
  model_version: string;
  criteria: {
    problem_understanding: { dq: { guard_recall_on_injected_errors: number; false_block_rate: number; injected_errors: number; heaping_flagged: string[] } };
    innovation: { linkage: { records: number; golden_children: number; review_pairs: number; pairwise_at_auto_link: { precision: number; recall: number; f1: number } } };
    technical: { snapshot_metrics: Record<string, Record<string, Snap>>; event_metrics: { B0: Lead; B1: Lead; B2: Lead; window: { onsets: number } }; monotonicity: { features: Record<string, { violations: number; checked: number }> } };
    impact: { backtest: { headline: Record<string, string | number>; note: string } };
    scalability: { costs: { total_per_awc_per_month: number; prices_status: string }; loadtest: null | { total: { requests: number; failures: number; p50_ms: number; p95_ms: number; rps: number }; setup: { users: number; server: string }; server_after: { peak_rss_mb: number }; capacity_estimate: { instances: number; peak_requests_per_second: number } } };
    responsible_ai: { fairness: { findings: Record<string, { recall_gap: number; meets_target: boolean }> }; guardrails: { runs: { label: string; n: number; passed: number }[] }; limitations: string[] };
  };
}

export default function Evidence() {
  const { pick } = useI18n();
  return (
    <Load<Bundle> path="evidence">
      {(d) => {
        const c = d.criteria;
        const dq = c.problem_understanding.dq;
        const link = c.innovation.linkage;
        const em = c.technical.event_metrics;
        const lt = c.scalability.loadtest;
        const mono = Object.values(c.technical.monotonicity.features);
        const split = Object.keys(c.technical.snapshot_metrics).find((k) => k.startsWith("test")) ?? Object.keys(c.technical.snapshot_metrics)[0]!;
        const snap = c.technical.snapshot_metrics[split]!;
        return (
          <>
            <h1 className="text-2xl font-bold">{pick("साक्ष्य केंद्र", "Evidence hub")}</h1>
            <p className="text-sm text-slate-600">{d.model_version} · All figures are measured on synthetic data: they validate the method, not a field effect.</p>
            <Section title="1 · Problem understanding — data quality first">
              <p>The guard caught <b>{pct(dq.guard_recall_on_injected_errors)}</b> of {dq.injected_errors} injected recording errors and blocked <b>{pct(dq.false_block_rate, 2)}</b> of clean readings. Heaping flagged: <b>{dq.heaping_flagged.join(", ") || "none"}</b>.</p>
            </Section>
            <Section title="2 · Innovation — Child-360 linkage, offline Hindi voice">
              <p>{link.records} records from five sources → <b>{link.golden_children}</b> children. Auto-link precision <b>{link.pairwise_at_auto_link.precision.toFixed(3)}</b>, recall <b>{link.pairwise_at_auto_link.recall.toFixed(3)}</b>, F1 <b>{link.pairwise_at_auto_link.f1.toFixed(3)}</b>; {link.review_pairs} uncertain pairs go to a person.</p>
            </Section>
            <Section title="3 · Technical — lead time against baselines" note={`${em.window.onsets} onsets, top-5 list per centre per week. B0 = today, B1 = growth only, B2 = Poshan Sajag.`}>
              <Table label="lead time" head={["Policy", "Flagged before onset", "≥30 days early", "Median lead (days)"]}
                rows={(["B0", "B1", "B2"] as const).map((k) => [k, pct(em[k].pct_flagged_before_onset), pct(em[k].pct_flagged_ge30d), em[k].median_lead_days])} />
              <p className="text-xs text-slate-600">The B2 − B1 gain at ≥30 days is modest; its 95% interval includes zero.</p>
              <Table label="model metrics" head={[split, "AUROC", "AUPRC", "ECE"]}
                rows={Object.entries(snap).filter(([, m]) => m.auroc !== undefined).map(([k, m]) => [k, m.auroc, m.auprc, m.ece_15])} />
              <p>Monotonicity violations: <b>{mono.reduce((a, m) => a + m.violations, 0)}</b> in {mono.reduce((a, m) => a + m.checked, 0)} checks.</p>
            </Section>
            <Section title="4 · Impact — replay of today's practice vs the daily list" note={c.impact.backtest.note}>
              <ul className="list-disc pl-5">{Object.entries(c.impact.backtest.headline).map(([k, v]) => <li key={k}>{k.replace(/_/g, " ")}: <b>{v}</b></li>)}</ul>
              <Link className="text-navy underline" to="/impact">Open the impact simulator →</Link>
            </Section>
            <Section title="5 · Scalability and cost">
              {lt ? (
                <p>{lt.setup.users} simulated workers on {lt.setup.server}: {lt.total.requests} requests, <b>{lt.total.failures}</b> failures, p50 <b>{lt.total.p50_ms} ms</b>, p95 <b>{lt.total.p95_ms} ms</b>, {lt.total.rps} req/s, peak memory <b>{lt.server_after.peak_rss_mb} MB</b>. State-scale estimate: {lt.capacity_estimate.peak_requests_per_second} req/s at peak ≈ {lt.capacity_estimate.instances} such instances (assumptions in docs).</p>
              ) : <p>Load test not run.</p>}
              <p>Running cost ≈ ₹{c.scalability.costs.total_per_awc_per_month} per centre per month — <b>{c.scalability.costs.prices_status}</b>.</p>
              <Link className="text-navy underline" to="/architecture">Architecture →</Link>
            </Section>
            <Section title="6 · Responsible AI">
              <Table label="fairness" head={["Attribute (not a model input)", "Recall gap", "≤5 points?"]}
                rows={Object.entries(c.responsible_ai.fairness.findings).map(([k, v]) => [k, pct(v.recall_gap), v.meets_target ? "✓ met" : "✗ not met"])} />
              <Table label="guardrails" head={["Assistant guardrail run", "Passed"]} rows={c.responsible_ai.guardrails.runs.map((r) => [r.label, `${r.passed}/${r.n}`])} />
              <Link className="text-navy underline" to="/responsible-ai">Responsible-AI centre →</Link>
            </Section>
          </>
        );
      }}
    </Load>
  );
}
