// Impact simulator: assumption sliders on top of the backtest. The server computes; the formula is shown.
import { useState } from "react";
import { useI18n } from "../../lib/i18n/i18n";
import { Bar, Load, Section, Table, pct } from "./common";

interface Sim {
  inputs: { k: number; effect: number; completion: number; incidence_per_1000_year: number; share_flagged_ge30d: number };
  assumptions: Record<string, string>; formula: string; averted_per_1000_children_year: number; band95: [number, number];
  sensitivity_effect: { effect: number; averted: number }[]; by_capacity: { k: number; share_flagged_ge30d: number; averted: number }[];
  scale_illustration: { label: string; awcs: number; children_per_awc: number; averted_per_year: number; note: string };
}

function Slider({ label, value, min, max, step, onChange, show }: { label: string; value: number; min: number; max: number; step: number; show: string; onChange: (v: number) => void }) {
  return (
    <label className="block">
      <span className="flex justify-between text-sm"><span>{label}</span><b>{show}</b></span>
      <input type="range" className="w-full" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} aria-label={label} />
    </label>
  );
}

export default function Impact() {
  const { pick } = useI18n();
  const [k, setK] = useState(5);
  const [effect, setEffect] = useState(0.2);
  const [completion, setCompletion] = useState(0.8);
  return (
    <>
      <h1 className="text-2xl font-bold">{pick("असर सिम्युलेटर", "Impact simulator")}</h1>
      <Section title="Assumptions" note="These are assumptions, not measurements. A pilot would measure them.">
        <Slider label="Intervention effect e (assumption — to be measured in pilot)" value={effect} min={0} max={0.4} step={0.01} onChange={setEffect} show={pct(effect, 0)} />
        <Slider label="Action completion rate c" value={completion} min={0} max={1} step={0.05} onChange={setCompletion} show={pct(completion, 0)} />
        <Slider label="List visits per centre per week k" value={k} min={1} max={10} step={1} onChange={setK} show={String(k)} />
      </Section>
      <Load<Sim> path={`impact/simulate?k=${k}&effect=${effect}&completion=${completion}`}>
        {(d) => {
          const maxE = Math.max(...d.sensitivity_effect.map((x) => x.averted), 0.01);
          const maxK = Math.max(...d.by_capacity.map((x) => x.averted), 0.01);
          return (
            <>
              <Section title="Projected MAM/SAM onsets averted per 1,000 children per year" note="Synthetic demo data">
                <p className="text-4xl font-bold text-navy" data-testid="averted">{d.averted_per_1000_children_year}</p>
                <p>95% band {d.band95[0]} – {d.band95[1]} (from the backtest's bootstrap over centres only)</p>
                <p className="rounded bg-slate-50 p-2 font-mono text-xs">{d.formula} = {d.inputs.incidence_per_1000_year} × {d.inputs.share_flagged_ge30d} × {d.inputs.completion} × {d.inputs.effect}</p>
                <p className="text-xs text-slate-600">I: {d.assumptions.incidence}. r(k): share of onsets flagged ≥30 days early.</p>
              </Section>
              <div className="grid gap-4 md:grid-cols-2">
                <Section title="Sensitivity to e">
                  <Table label="sensitivity" head={["e", "Averted"]} rows={d.sensitivity_effect.map((x) => [pct(x.effect, 0), <Bar key="b" value={x.averted} max={maxE} label={String(x.averted)} />])} />
                </Section>
                <Section title="Sensitivity to capacity k">
                  <Table label="capacity" head={["k", "Averted"]} rows={d.by_capacity.map((x) => [x.k, <Bar key="b" value={x.averted} max={maxK} label={String(x.averted)} colour="#eb6834" />])} />
                </Section>
              </div>
              <Section title={`Scale-up: ${d.scale_illustration.label}`} note={d.scale_illustration.note}>
                <p>{d.scale_illustration.awcs.toLocaleString("en-IN")} centres × {d.scale_illustration.children_per_awc} children ≈ <b>{d.scale_illustration.averted_per_year.toLocaleString("en-IN")}</b> onsets per year under these assumptions.</p>
              </Section>
              <Section title="How a pilot would measure the real effect">
                <p>Stepped-wedge rollout over about 40 centres for 6 months, aligned with the June–September Sambhav cycle: every centre gets the tool, in randomised order, and onset rates are compared before and after the switch.</p>
              </Section>
            </>
          );
        }}
      </Load>
    </>
  );
}
