// Live evidence for the responsible-AI claims: verify the audit chain, switch services off to watch the
// fallbacks, and see which external providers are configured.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button, ErrorBox } from "../../components/ui";
import { api } from "../../lib/api/client";
import { useSession } from "../../lib/session";
import { Section, Table } from "./common";

const PRIVACY: [string, string][] = [
  ["Workers see only their own centre's children", "test_api.py (role scope)"],
  ["Names and phone numbers encrypted at rest", "test_api.py"],
  ["Every record view is logged with its purpose", "test_hardening.py::test_who_viewed_a_child"],
  ["No names, phone numbers or exact birth dates sent to an LLM", "test_assistant.py"],
  ["Logs scrub phone numbers, e-mails and Aadhaar-like numbers", "test_hardening.py (scrubber)"],
  ["Aadhaar numbers rejected in free text", "test_hardening.py"],
];

export default function Controls() {
  const s = useSession();
  const qc = useQueryClient();
  const role = s?.user.role;
  const verify = useMutation({ mutationFn: api.verifyAudit });
  const chaos = useQuery({ queryKey: ["chaos", s?.user.id], queryFn: api.chaos, enabled: role === "admin", retry: false });
  // set in the click handler itself: the box must not flip back while the request is on its way
  const [clicked, setClicked] = useState<{ key: string; value: boolean } | null>(null);
  const set = useMutation({
    mutationFn: ({ key, value }: { key: string; value: boolean }) => api.setChaos(key, value),
    // keep the new state on screen while everything else refetches
    onSuccess: (data) => { qc.setQueryData(["chaos", s?.user.id], data); void qc.invalidateQueries(); },
    onSettled: () => setClicked(null),
  });
  const providers = useQuery({ queryKey: ["providers", s?.user.id], queryFn: api.providers, enabled: !!s });
  return (
    <>
      <Section title="Privacy controls" note="Each control and the automated test that checks it.">
        <Table label="privacy" head={["Control", "Test"]} rows={PRIVACY} />
      </Section>
      {(role === "admin" || role === "cdpo") && (
        <Section title="Tamper-evident audit log" note="Each row carries the hash of the one before it.">
          <Button variant="outline" disabled={verify.isPending} onClick={() => verify.mutate()} data-testid="verify-chain">Verify audit chain</Button>
          {verify.data && (
            <p className={`font-semibold ${verify.data.valid ? "text-green-700" : "text-tier-red"}`} data-testid="chain-result">
              {verify.data.valid ? `Chain intact · ${verify.data.checked} rows` : `Chain broken at row ${verify.data.first_bad_id ?? "(rows removed)"}`}
            </p>
          )}
          {verify.isError && <ErrorBox error={verify.error} />}
        </Section>
      )}
      {role === "admin" && chaos.data && (
        <Section title="Failure switches (demo only)" note="Turn a service off and use the app: the fallback takes over. Not available in production.">
          {chaos.data.toggles.map((t) => (
            <label key={t.key} className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 p-2">
              <span>{t.en} · {t.hi}</span>
              <input type="checkbox" role="switch" className="h-6 w-6" checked={clicked?.key === t.key ? clicked.value : t.value} disabled={set.isPending}
                onChange={(e) => { const next = { key: t.key, value: e.target.checked }; setClicked(next); set.mutate(next); }} data-testid={`chaos-${t.key}`} />
            </label>
          ))}
          {set.isError && <ErrorBox error={set.error} />}
        </Section>
      )}
      {providers.data && (
        <Section title="External providers" note="Every one is optional; each has a fallback.">
          <Table label="providers" head={["Provider", "Kind", "Configured", "Docs checked", "Circuit", "Calls today", "Est. ₹ today"]}
            rows={providers.data.providers.map((p) => [p.name, p.kind, p.configured ? "yes" : "no", p.verified_docs ?? "not re-checked", p.circuit, p.calls_today, p.priced ? p.est_cost_today_inr : "not priced"])} />
        </Section>
      )}
    </>
  );
}
