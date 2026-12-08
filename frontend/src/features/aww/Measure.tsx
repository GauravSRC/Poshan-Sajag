// Log a measurement by voice or keypad. The phone computes z-scores, runs the data-quality guard and the WHO
// safety rules on-device (works offline, instantly). Voice values are always read back and confirmed.
// The server stays authoritative: online readings are posted; offline readings go to the outbox.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import type { AnthroInstance } from "@flame-cai/anthro";
import { Keypad } from "../../components/Keypad";
import { Button, Card, ErrorBox, Icon, SpeakButton, Spinner, TierBadge } from "../../components/ui";
import { VoiceInput } from "../../components/VoiceInput";
import { api, isOfflineError } from "../../lib/api/client";
import type { MeasurementResult, TierId } from "../../lib/api/types";
import { classify, dqCheck, loadAnthro, type DQResult, type Prior, type Sex } from "../../lib/growth/growth";
import { useI18n } from "../../lib/i18n/i18n";
import { enqueue, getCached, newClientId, putCached, useSync } from "../../lib/offline/sync";
import { parse, type Field, type ParseResult } from "../../lib/voice/numparse";
import type { CaptureResult } from "../../lib/voice/capture";
import { mentionedChild, type NamedChild } from "../../lib/voice/childMatch";
import { speak } from "../../lib/voice/speak";
import { useServerAsr } from "../../lib/voice/useServerAsr";
import { useChildCard, type LocalReading } from "./ChildCard";

const FIELDS: Field[] = ["weight", "height", "muac"];
const KEY: Record<Field, "weight_kg" | "height_cm" | "muac_mm"> = { weight: "weight_kg", height: "height_cm", muac: "muac_mm" };
type Voice = { phase: "idle" } | { phase: "confirm"; text: string; parsed: ParseResult }
  | { phase: "error"; text: string; msg: string };
const UNIT_HI = { kg: "किलो", g: "ग्राम", cm: "सेमी", mm: "मिमी" } as const;

function useAnthro() {
  const [a, setA] = useState<AnthroInstance | null>(null);
  const [err, setErr] = useState(false);
  useEffect(() => { loadAnthro().then(setA, () => setErr(true)); }, []);
  return { a, err };
}

export function Measure() {
  const { id = "" } = useParams();
  const [sp] = useSearchParams();
  const mid = sp.get("mid");
  const { t, pick } = useI18n();
  const nav = useNavigate();
  const qc = useQueryClient();
  const { online } = useSync();
  const card = useChildCard(id);
  const { a: anthro, err: anthroErr } = useAnthro();
  const serverAsr = useServerAsr(online);

  const [field, setField] = useState<Field>("weight");
  const [values, setValues] = useState<Record<Field, string>>({ weight: sp.get("w") ?? "", height: "", muac: "" });
  const [oedema, setOedema] = useState(false);
  const [voice, setVoice] = useState<Voice>({ phase: "idle" });
  const [typed, setTyped] = useState("");
  const [server, setServer] = useState<MeasurementResult | null>(null);
  const [result, setResult] = useState<null | "saved" | "queued">(null);
  const [busy, setBusy] = useState(false);
  const [usedVoice, setUsedVoice] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const clientId = useRef(newClientId());

  const c = card.data?.data;
  const today = c?.assessment.as_of ?? new Date().toISOString().slice(0, 10);
  const history: Prior[] = useMemo(() => (c?.growth ?? []).map((g) => ({ on: g.date, weight_kg: g.weight_kg, height_cm: g.height_cm })), [c]);
  const lastHeight = [...history].reverse().find((h) => h.height_cm !== null)?.height_cm ?? null;
  const num = (f: Field) => (values[f] === "" || values[f] === "." ? null : Number(values[f]));
  const reading = { on: today, weight_kg: num("weight"), height_cm: num("height") ?? lastHeight, muac_mm: num("muac"), oedema };
  const hasValue = reading.weight_kg !== null || num("height") !== null || reading.muac_mm !== null || oedema;

  // ---- on-device check (z-scores, DQ guard, safety rules), recomputed on every change
  const check: (DQResult & { tier: TierId | null }) | null = useMemo(() => {
    if (!anthro || !c || !hasValue) return null;
    const dq = dqCheck(anthro, c.child.sex as Sex, c.child.dob, reading, history, today);
    const safety = classify(dq.z.age_months, dq.z.whz, dq.z.waz, reading.muac_mm, oedema);
    const tier: TierId | null = dq.status !== "ok" ? "check" : safety.tier ?? "ok";
    return { ...dq, tier };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anthro, c, values, oedema, today, history]);

  const awc = card.data?.data.child.awc ?? "";
  const roster = useQuery({ queryKey: ["roster", awc], queryFn: () => api.roster(awc), enabled: online && !!awc, retry: false, staleTime: 300_000 });

  // ---- voice: nothing here saves; the confirmation card only fills the keypad value after a tick
  const handleText = useCallback((text: string, server?: CaptureResult["parsed"]) => {
    const guess = parse(text);
    let p = guess.field ? guess : parse(text, field);
    if ((!p.ok || p.value === null) && server?.ok && server.field && server.value !== null) {
      p = { ...server, field: server.field as Field, unit: server.unit as ParseResult["unit"], reason: null, confirm: true };
    }
    if (!p.ok || p.value === null || !p.field) {
      setVoice({ phase: "error", text, msg: p.reason === "out_of_range" ? t("measure.out_of_range") : t("measure.not_understood") });
      return;
    }
    setVoice({ phase: "confirm", text, parsed: p });
    if (p.readback_hi) void speak(t("measure.readback", { value: p.readback_hi }));
  }, [field, t]);
  const onHeard = useCallback((r: CaptureResult) => {
    if (r.text) handleText(r.text, r.parsed);
    else setVoice({ phase: "idle" });
  }, [handleText]);

  if (card.isLoading) return <Spinner />;
  if (card.isError || !c) return <ErrorBox error={card.error} onRetry={() => void card.refetch()} />;

  const setVal = (f: Field, v: string) => { setValues((x) => ({ ...x, [f]: v })); setServer(null); setResult(null); };

  const mention = voice.phase === "confirm"
    ? mentionedChild(voice.text, c.child, (roster.data?.children ?? []).map((x) => x.child as NamedChild)) : null;
  const wrongChild = mention?.kind === "other" ? mention.children : [];
  const acceptVoice = () => {
    if (voice.phase !== "confirm" || !voice.parsed.field || wrongChild.length) return;
    const f = voice.parsed.field as Field;
    setField(f);
    setVal(f, String(voice.parsed.value));
    setUsedVoice(true);
    setVoice({ phase: "idle" });
  };

  // ---- save
  const body = () => ({
    client_id: clientId.current, date: today, source: usedVoice ? "voice" : "keypad",
    ...Object.fromEntries(FIELDS.filter((f) => num(f) !== null).map((f) => [KEY[f], num(f)])), oedema,
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["child", id] });
    void qc.invalidateQueries({ queryKey: ["today"] });
    void qc.invalidateQueries({ queryKey: ["followups"] });
  };
  const saveLocal = async () => {
    const list = (await getCached<LocalReading[]>(`local:${id}`)) ?? [];
    list.push({ client_id: clientId.current, date: today, weight_kg: reading.weight_kg, height_cm: num("height"), muac_mm: reading.muac_mm,
      tier: check?.tier ?? null, dq: check?.status ?? "unchecked", whz: check?.z.whz ?? null });
    await putCached(`local:${id}`, list);
  };
  const save = async (confirmAnyway: boolean) => {
    if (mid && confirmAnyway && values.weight === (sp.get("w") ?? "") && !values.height && !values.muac) return confirmPending();
    setBusy(true); setError(null);
    const b = body();
    try {
      let res: MeasurementResult;
      if (mid) res = await api.correct(mid, b);
      else res = server && server.dq && server.dq.status !== "ok" ? await api.correct(server.measurement.id, { ...b, client_id: newClientId() }) : await api.measure(id, b);
      if (res.dq && res.dq.status !== "ok" && confirmAnyway) res = await api.confirm(res.measurement.id);
      setServer(res);
      if (!res.dq || res.dq.status === "ok" || res.measurement.confirmed) { setResult("saved"); refresh(); }
    } catch (e) {
      if (!isOfflineError(e)) { setError(e); return; }
      await enqueue(mid ? { kind: "correct", measurement_id: mid, payload: b, client_id: b.client_id } : { kind: "measurement", child_id: id, payload: b, client_id: b.client_id });
      await saveLocal();
      setResult("queued"); refresh();
    } finally { setBusy(false); }
  };
  const confirmPending = async () => {
    if (!mid) return;
    setBusy(true);
    try {
      await api.confirm(mid); setResult("saved"); refresh();
    } catch (e) {
      if (!isOfflineError(e)) { setError(e); return; }
      await enqueue({ kind: "confirm", measurement_id: mid, payload: {} }); setResult("queued");
    } finally { setBusy(false); }
  };
  const reweigh = () => { setVal("weight", ""); setField("weight"); setServer(null); void speak(t("measure.reweigh")); };

  const serverIssues = server?.dq && server.dq.status !== "ok" ? server.dq.issues : [];
  const issues = serverIssues.length ? serverIssues : check?.issues.filter((i) => i.severity !== "info") ?? [];
  const status = serverIssues.length ? server!.dq!.status : check?.status ?? "ok";

  if (result) {
    return (
      <Card className="space-y-3 text-center" data-testid="measure-result">
        <Icon name={result === "saved" ? "check" : "cloud-off"} className="mx-auto h-12 w-12 text-green-700" />
        <p className="text-lg font-bold">{result === "saved" ? t("measure.saved") : t("measure.queued")}</p>
        {server?.assessment && <TierBadge tier={server.assessment.tier} label={pick(server.assessment.tier_hi, server.assessment.tier_en)} />}
        {!server && check?.tier && <div><TierBadge tier={check.tier} /><p className="text-xs text-slate-600">{t("child.offline_estimate")}</p></div>}
        {server?.action && <p className="font-semibold">{pick(server.action.text_hi, server.action.text_en)}</p>}
        <Button className="w-full" onClick={() => nav(`/child/${id}`, { replace: true })}>{t("common.back")}</Button>
      </Card>
    );
  }

  return (
    <div className="space-y-3">
      <div>
        <h2 className="text-xl font-bold">{t("measure.title")}</h2>
        <p className="text-sm text-slate-600">{pick(c.child.name_hi, c.child.name_en)} · {today}{mid ? ` · ${t("child.pending")}` : ""}</p>
      </div>

      <div className="grid grid-cols-3 gap-2" role="tablist">
        {FIELDS.map((f) => (
          <button key={f} type="button" role="tab" aria-selected={field === f} onClick={() => setField(f)} data-testid={`field-${f}`}
            className={`tap rounded-xl p-2 text-left ring-2 ${field === f ? "bg-white ring-navy" : "bg-slate-50 ring-transparent"}`}>
            <span className="block text-xs text-slate-600">{t(`measure.${f}`)}</span>
            <span className="block text-2xl font-bold" data-testid={`value-${f}`}>{values[f] || "—"}</span>
          </button>
        ))}
      </div>
      {!values.height && lastHeight && <p className="text-xs text-slate-600">{t("measure.height")}: {lastHeight} ({pick("पिछला", "last")})</p>}

      {hasValue && (
        <Card className={`space-y-2 border-l-4 ${status === "ok" ? "border-green-600" : status === "warn" ? "border-amber-500" : "border-tier-red"}`} data-testid="dq">
          <p className="text-xs font-semibold uppercase text-slate-600">{serverIssues.length ? "Server" : t("measure.on_device")}{anthroErr ? " · WHO tables unavailable" : ""}</p>
          {check && (
            <p className="text-sm">
              {check.z.whz !== null && <>WHZ <b>{check.z.whz.toFixed(2)}</b> · </>}
              {check.z.waz !== null && <>WAZ <b>{check.z.waz.toFixed(2)}</b> · </>}
              {check.tier && <TierBadge tier={check.tier} size="sm" />}
            </p>
          )}
          {issues.map((i) => (
            <div key={i.code} className="flex items-start gap-2" role="alert">
              <p className="flex-1 font-semibold">{pick(i.message_hi, i.message_en)}</p>
              <SpeakButton text={i.message_hi} />
            </div>
          ))}
          {check?.suggested?.weight_kg && (
            <Button variant="outline" onClick={() => setVal("weight", String(check.suggested!.weight_kg))}>→ {check.suggested.weight_kg} {t("common.kg")}</Button>
          )}
          {error != null && <p className="text-sm text-tier-red">{error instanceof Error ? error.message : String(error)}</p>}
          {status === "ok" ? (
            <Button className="w-full" disabled={busy} onClick={() => void save(false)} data-testid="save">{t("measure.save")}</Button>
          ) : status === "warn" ? (
            <div className="grid grid-cols-2 gap-2">
              <Button variant="accent" onClick={reweigh} data-testid="reweigh">{t("measure.reweigh")}</Button>
              <Button variant="outline" disabled={busy} onClick={() => void save(true)} data-testid="confirm-anyway">{t("measure.confirm_anyway")}</Button>
            </div>
          ) : (
            <Button variant="accent" className="w-full" onClick={reweigh}>{t("measure.reweigh")}</Button>
          )}
        </Card>
      )}
      <Card className="space-y-2">
        <VoiceInput label={t("measure.speak")} field={field} online={online} serverConfigured={serverAsr} onResult={onHeard} testId="speak" />
        {voice.phase === "error" && <p className="text-sm font-semibold text-tier-red" role="alert">{`${t("measure.heard", { text: voice.text })} — ${voice.msg}`}</p>}
        {voice.phase === "confirm" && voice.parsed.field && (
          <div className="rounded-xl bg-blue-50 p-3" data-testid="readback">
            <p className="text-sm text-slate-600">{t("measure.heard", { text: voice.text })}</p>
            <dl className="mt-1 grid grid-cols-[auto_1fr] items-baseline gap-x-3" data-testid="confirm-card">
              <dt className="text-sm text-slate-600">बच्चा · Child</dt>
              <dd className="font-bold">{pick(c.child.name_hi, c.child.name_en)}</dd>
              <dt className="text-sm text-slate-600">{t(`measure.${voice.parsed.field}`)}</dt>
              <dd className="text-2xl font-bold">{voice.parsed.value} {voice.parsed.unit ? UNIT_HI[voice.parsed.unit] : ""}</dd>
              <dt className="text-sm text-slate-600">तारीख़ · Date</dt>
              <dd className="font-bold">{today.split("-").reverse().join("/")}</dd>
            </dl>
            <div className="flex items-center gap-2">
              <p className="flex-1 font-semibold">{t("measure.readback", { value: voice.parsed.readback_hi ?? String(voice.parsed.value) })}</p>
              <SpeakButton text={t("measure.readback", { value: voice.parsed.readback_hi ?? String(voice.parsed.value) })} />
            </div>
            {wrongChild.length > 0 && (
              <div className="mt-2 space-y-1 rounded-lg bg-red-50 p-2 text-sm text-red-900" role="alert" data-testid="wrong-child">
                <p className="font-semibold">आपने दूसरे बच्चे का नाम लिया, इसलिए यहाँ नहीं जुड़ेगा। · You named a different child, so this will not be added here.</p>
                {wrongChild.map((k) => (
                  <Button key={k.id} variant="outline" onClick={() => {
                    const q = voice.parsed.field === "weight" ? `?w=${voice.parsed.value}` : "";
                    nav(`/child/${k.id}/measure${q}`);
                  }}>→ {pick(k.name_hi ?? "", k.name_en ?? "")}</Button>
                ))}
              </div>
            )}
            <div className="mt-2 grid grid-cols-2 gap-2">
              <Button onClick={acceptVoice} disabled={wrongChild.length > 0} data-testid="readback-yes">✓ {t("measure.yes")}</Button>
              <Button variant="outline" onClick={() => setVoice({ phase: "idle" })} data-testid="readback-no">✗ {t("measure.no")}</Button>
            </div>
          </div>
        )}
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (typed.trim()) handleText(typed.trim()); }}>
          <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="“सात किलो दो सौ ग्राम”" aria-label={t("measure.speak")}
            className="min-w-0 flex-1 rounded-lg border border-slate-300 p-2" data-testid="utterance" lang="hi" />
          <Button type="submit" variant="outline">↵</Button>
        </form>
        {!serverAsr && <p className="text-xs text-slate-600">{t("measure.voice_browser")}</p>}
      </Card>

      <Card className="p-2"><Keypad value={values[field]} onChange={(v) => setVal(field, v)} decimals /></Card>
      <label className="flex items-center gap-2 rounded-xl bg-white p-3 ring-1 ring-slate-200">
        <input type="checkbox" className="h-6 w-6" checked={oedema} onChange={(e) => { setOedema(e.target.checked); setServer(null); }} />
        {t("measure.oedema")}
      </label>

      {mid && !hasValue && <Button className="w-full" variant="outline" disabled={busy} onClick={() => void confirmPending()}>{t("measure.confirm_anyway")}</Button>}
    </div>
  );
}
