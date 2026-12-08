// "क्यों?" / "क्या करूँ?" and free questions, typed or spoken: a grounded Hindi answer with cited sources.
// It never changes a tier or action.
import { useMutation } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { AnswerAudio } from "../../components/AnswerAudio";
import { Button, SourceChip, Spinner } from "../../components/ui";
import { VoiceInput } from "../../components/VoiceInput";
import { VoiceNotice } from "../../components/VoiceNotice";
import { api, isOfflineError } from "../../lib/api/client";
import type { AskResult } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { useSync } from "../../lib/offline/sync";
import { withTimeout, type CaptureResult } from "../../lib/voice/capture";
import { useServerAsr } from "../../lib/voice/useServerAsr";

const ANSWER_TIMEOUT_MS = 15_000;
type Kind = "why" | "what" | "free";
type Question = { question: string; kind: Kind; spoken: boolean };

export function AskPanel({ childId, kind, initial }: { childId?: string; kind: Kind; initial?: string }) {
  const { t } = useI18n();
  const { online } = useSync();
  const serverAsr = useServerAsr(online);
  const [question, setQuestion] = useState("");
  const [spoken, setSpoken] = useState(false);
  const [answers, setAnswers] = useState<{ q: string; a: AskResult; spoken: boolean }[]>([]);
  const ask = useMutation({
    mutationFn: (b: Question) =>
      withTimeout((signal) => api.ask({ question: b.question, kind: b.kind, child_id: childId }, signal), ANSWER_TIMEOUT_MS),
    onSuccess: (a, b) => setAnswers((xs) => [...xs, { q: b.question, a, spoken: b.spoken }]),
  });
  const { mutate } = ask;
  useEffect(() => { if (online && initial) mutate({ question: initial, kind, spoken: false }); }, [initial, kind, online, mutate]);

  // the transcript goes into the question box so the worker can correct it before sending
  const onHeard = useCallback((r: CaptureResult) => {
    if (r.text) { setQuestion(r.text.slice(0, 500)); setSpoken(true); }
  }, []);

  const send = () => {
    const q = question.trim();
    if (!q || !online || ask.isPending) return;
    mutate({ question: q, kind: "free", spoken });
    setQuestion("");
    setSpoken(false);
  };
  const timedOut = (ask.error as { name?: string } | null)?.name === "TimeoutError";

  return (
    <div className="space-y-3" data-testid={`ask-${kind}`}>
      {!online && <p className="text-sm text-amber-800">{t("ask.offline")}</p>}
      {answers.map(({ q, a, spoken: wasSpoken }, i) => (
        <div key={i} className="rounded-xl bg-slate-50 p-3" data-testid="answer">
          {(i > 0 || !initial) && <p className="mb-1 text-sm font-semibold text-slate-600">“{q}”</p>}
          <p className="whitespace-pre-line text-base" lang="hi">{a.answer_hi}</p>
          <AnswerAudio text={a.answer_hi} autoPlay={wasSpoken && i === answers.length - 1} />
          {a.citations.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1">
              <span className="text-xs text-slate-600">{t("ask.sources")}:</span>
              {a.citations.map((c) => <SourceChip key={c.id} label={c.title} />)}
            </div>
          )}
          <p className="mt-1 text-xs text-slate-600">
            {a.ai_generated ? t("ask.ai") : t("ask.template")}{a.fallback_used ? ` · ${a.fallback_reason ?? "fallback"}` : ""} · {a.disclaimer_hi}
          </p>
          {a.escalate && <p className="mt-1 text-sm font-semibold text-tier-red">{t("ask.escalate")}</p>}
        </div>
      ))}
      {ask.isPending && <Spinner />}
      {ask.isError && (timedOut ? <VoiceNotice code="answer_timeout" />
        : <p className="text-sm text-tier-red">{isOfflineError(ask.error) ? t("ask.offline") : t("common.error")}</p>)}
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t("ask.placeholder")} maxLength={500}
          className="min-w-0 flex-1 rounded-lg border border-slate-300 p-2" aria-label={t("ask.placeholder")} data-testid="question" />
        <Button type="submit" disabled={!online || ask.isPending} data-testid="ask-send">{t("ask.send")}</Button>
      </form>
      <VoiceInput label="🎙 बोलकर पूछें / Ask by voice" online={online} serverConfigured={serverAsr} onResult={onHeard} testId="ask-voice" />
    </div>
  );
}
