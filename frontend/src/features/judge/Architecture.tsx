// Architecture diagram rendered as plain boxes (no diagram library in the bundle).
import { API } from "../../lib/api/client";
import { useI18n } from "../../lib/i18n/i18n";
import { Section } from "./common";

const LAYERS: { title: string; boxes: [string, string][] }[] = [
  { title: "Sources (assumed schemas)", boxes: [["Poshan Tracker", "growth"], ["FRS", "THR / hot meal"], ["eKavach", "illness, referral"], ["U-WIN", "vaccines"], ["Family ID", "household"]] },
  { title: "Offline pipeline", boxes: [["Child-360 linkage", "Splink, Hindi names"], ["Features", "snapshot per child"], ["Forecaster", "LightGBM, monotone, calibrated"], ["Evidence", "metrics, fairness, drift"]] },
  { title: "API (FastAPI, one small instance)", boxes: [["Safety rules", "WHO 2023, run first"], ["Data-quality guard", "re-weigh prompts"], ["Action engine", "one task per child"], ["Assistant", "BM25 + guardrails"], ["RBAC · audit · encryption", "privacy"], ["SQLite / Postgres", "storage"]] },
  { title: "Phone and web (PWA)", boxes: [["Worker app", "Hindi, voice, offline"], ["On-device checks", "z-scores, DQ, rules"], ["Outbox sync", "encrypted cache"], ["Supervisor / CDPO", "dashboards"]] },
  { title: "Optional providers (pluggable, with fallback)", boxes: [["Speech", "Sarvam → Bhashini → device"], ["LLM", "Anthropic / OpenAI-compatible / none"]] },
];

export default function Architecture() {
  const { pick } = useI18n();
  return (
    <>
      <h1 className="text-2xl font-bold">{pick("सिस्टम का ढाँचा", "Architecture")}</h1>
      <div className="space-y-1" role="img" aria-label="Data flows from sources through the offline pipeline and the API to the phone app; speech and language providers are optional.">
        {LAYERS.map((l, i) => (
          <div key={l.title}>
            {i > 0 && <p className="text-center text-xl leading-none text-navy">{i === LAYERS.length - 1 ? "↕" : "↓"}</p>}
            <div className="rounded-2xl border-2 border-navy/20 bg-white p-3">
              <h2 className="mb-2 text-sm font-bold text-navy">{l.title}</h2>
              <div className="flex flex-wrap gap-2">
                {l.boxes.map(([a, b]) => (
                  <div key={a} className="min-w-36 flex-1 rounded-xl bg-slate-50 p-2 ring-1 ring-slate-200">
                    <p className="text-sm font-semibold">{a}</p><p className="text-xs text-slate-600">{b}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ))}
      </div>
      <Section title="Path to production">
        <p>Pilot → district → state, as a module inside Poshan Tracker / eKavach through APIs; Bhashini as the default voice in a government deployment; ABHA linkage; scheduled retraining with drift and fairness monitoring.</p>
        <p>Source schemas are assumed and pending official data dictionaries: <a className="text-navy underline" href={`${API}/integration/schemas`} target="_blank" rel="noreferrer">view them</a>. API reference: <code>/docs</code> on the API host.</p>
      </Section>
    </>
  );
}
