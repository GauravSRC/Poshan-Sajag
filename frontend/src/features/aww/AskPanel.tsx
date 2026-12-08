// "क्यों?" / "क्या करूँ?": grounded Hindi answer with cited sources. It never changes a tier or action.
import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Button, SourceChip, SpeakButton, Spinner } from "../../components/ui";
import { api, isOfflineError } from "../../lib/api/client";
import type { AskResult } from "../../lib/api/types";
import { useI18n } from "../../lib/i18n/i18n";
import { useSync } from "../../lib/offline/sync";

export function AskPanel({ childId, kind, initial }: { childId?: string; kind: "why" | "what" | "free"; initial: string }) {
  const { t } = useI18n();
  const { online } = useSync();
  const [question, setQuestion] = useState("");
  const [answers, setAnswers] = useState<{ q: string; a: AskResult }[]>([]);
  const ask = useMutation({
    mutationFn: (b: { question: string; kind: "why" | "what" | "free" }) => api.ask({ ...b, child_id: childId }),
    onSuccess: (a, b) => setAnswers((xs) => [...xs, { q: b.question, a }]),
  });
  const { mutate } = ask;
  useEffect(() => { if (online) mutate({ question: initial, kind }); }, [initial, kind, online, mutate]);

  if (!online && !answers.length) return <p className="text-sm text-amber-800">{t("ask.offline")}</p>;
  return (
    <div className="space-y-3" data-testid={`ask-${kind}`}>
      {answers.map(({ q, a }, i) => (
        <div key={i} className="rounded-xl bg-slate-50 p-3">
          {i > 0 && <p className="mb-1 text-sm font-semibold text-slate-600">“{q}”</p>}
          <div className="flex items-start gap-2">
            <p className="flex-1 whitespace-pre-line text-base" lang="hi">{a.answer_hi}</p>
            <SpeakButton text={a.answer_hi} />
          </div>
          {a.citations.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1">
              <span className="text-xs text-slate-600">{t("ask.sources")}:</span>
              {a.citations.map((c) => <SourceChip key={c.id} label={c.title} />)}
            </div>
          )}
          <p className="mt-1 text-xs text-slate-500">
            {a.ai_generated ? t("ask.ai") : t("ask.template")}{a.fallback_used ? ` · ${a.fallback_reason ?? "fallback"}` : ""} · {a.disclaimer_hi}
          </p>
          {a.escalate && <p className="mt-1 text-sm font-semibold text-tier-red">{t("ask.escalate")}</p>}
        </div>
      ))}
      {ask.isPending && <Spinner />}
      {ask.isError && <p className="text-sm text-tier-red">{isOfflineError(ask.error) ? t("ask.offline") : t("common.error")}</p>}
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (question.trim()) { ask.mutate({ question: question.trim(), kind: "free" }); setQuestion(""); } }}>
        <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t("ask.placeholder")} maxLength={500}
          className="min-w-0 flex-1 rounded-lg border border-slate-300 p-2" aria-label={t("ask.placeholder")} />
        <Button type="submit" disabled={!online || ask.isPending}>{t("ask.send")}</Button>
      </form>
    </div>
  );
}
