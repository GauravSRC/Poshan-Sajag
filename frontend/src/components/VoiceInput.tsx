// Microphone button with every state visible: asking permission, recording (timer + stop), working, or the
// phone's own recogniser. Failures are shown in Hindi and English; typing always stays available.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api/client";
import { captureSpeech, type CapturePhase, type CaptureResult } from "../lib/voice/capture";
import type { VoiceCode } from "../lib/voice/messages";
import { browserAsrAvailable, recogniseOnDevice, startRecording } from "../lib/voice/recorder";
import { stopSpeaking } from "../lib/voice/speak";
import { MAX_SECONDS } from "../lib/voice/wav";
import { Button, Spinner } from "./ui";
import { VoiceNotice } from "./VoiceNotice";

function Timer() {
  const [s, setS] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const id = setInterval(() => setS(Math.min(MAX_SECONDS, Math.floor((Date.now() - started) / 1000))), 250);
    return () => clearInterval(id);
  }, []);
  return <span className="font-mono tabular-nums" data-testid="voice-timer">{`0:${String(s).padStart(2, "0")} / 0:${MAX_SECONDS}`}</span>;
}

interface Props {
  label: string;
  field?: string;
  online: boolean;
  serverConfigured: boolean;
  disabled?: boolean;
  testId: string;
  onResult: (r: CaptureResult) => void;
}

export function VoiceInput({ label, field, online, serverConfigured, disabled, testId, onResult }: Props) {
  const [phase, setPhase] = useState<CapturePhase | null>(null);
  const [notice, setNotice] = useState<VoiceCode | null>(null);
  const stopRef = useRef<(() => void) | null>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; stopRef.current?.(); };
  }, []);

  const start = useCallback(async () => {
    stopSpeaking();
    setNotice(null);
    setPhase({ phase: "permission" });
    const result = await captureSpeech(
      {
        online,
        serverConfigured,
        secureContext: window.isSecureContext,
        record: startRecording,
        transcribe: (wav, signal) => api.asr(wav, field, signal),
        deviceAvailable: browserAsrAvailable,
        deviceRecognise: () => recogniseOnDevice(),
      },
      (p) => {
        stopRef.current = p.phase === "recording" ? p.stop : null;
        if (alive.current) setPhase(p);
      },
    );
    if (!alive.current) return;
    stopRef.current = null;
    setPhase(null);
    setNotice(result.text ? null : result.notices.at(-1) ?? "empty");
    onResult(result);
  }, [field, online, serverConfigured, onResult]);

  return (
    <div className="space-y-2">
      <Button variant="accent" className="w-full text-lg" icon={label.startsWith("🎙") ? undefined : "mic"} disabled={disabled || phase !== null} onClick={() => void start()} data-testid={testId}>
        {label}
      </Button>
      {phase?.phase === "permission" && <p className="text-sm text-slate-600" role="status">माइक की अनुमति दें · Allow the microphone</p>}
      {phase?.phase === "recording" && (
        <div className="flex items-center justify-between gap-2 rounded-lg bg-red-50 p-2" role="status">
          <span className="flex items-center gap-2 text-sm font-semibold text-red-800">
            <span className="h-3 w-3 animate-pulse rounded-full bg-red-600" />बोलिए · Listening <Timer />
          </span>
          <Button variant="danger" onClick={phase.stop} data-testid="voice-stop">रोकें · Stop</Button>
        </div>
      )}
      {phase?.phase === "working" && <Spinner />}
      {phase?.phase === "device" && (
        <>
          {phase.after && <VoiceNotice code={phase.after} tone="info" />}
          <VoiceNotice code="say_again" tone="info" />
        </>
      )}
      {notice && <VoiceNotice code={notice} />}
    </div>
  );
}
