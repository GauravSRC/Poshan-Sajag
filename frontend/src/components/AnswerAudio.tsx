// Play, stop and replay for a spoken Hindi answer. Starts by itself when the question was spoken.
import { useCallback, useEffect, useRef, useState } from "react";
import { speak, stopSpeaking } from "../lib/voice/speak";
import { Button } from "./ui";
import { VoiceNotice } from "./VoiceNotice";

export function AnswerAudio({ text, autoPlay }: { text: string; autoPlay: boolean }) {
  const [state, setState] = useState<"idle" | "playing" | "failed">("idle");
  const [played, setPlayed] = useState(false);
  const started = useRef(false);

  const play = useCallback(async () => {
    setState("playing");
    setPlayed(true);
    const via = await speak(text, () => setState((s) => (s === "failed" ? s : "idle")));
    if (via === "none") setState("failed");
  }, [text]);

  useEffect(() => {
    if (autoPlay && !started.current) { started.current = true; void play(); }
  }, [autoPlay, play]);
  useEffect(() => () => stopSpeaking(), []);

  return (
    <div className="mt-2 space-y-1" data-testid="answer-audio" data-state={state}>
      {state === "playing" ? (
        <Button variant="danger" onClick={() => { stopSpeaking(); setState("idle"); }} data-testid="audio-stop">⏹ रोकें · Stop</Button>
      ) : (
        <Button variant="outline" icon="speaker" onClick={() => void play()} data-testid="audio-replay">
          {played ? "फिर सुनें · Replay" : "सुनें · Listen"}
        </Button>
      )}
      {state === "failed" && <VoiceNotice code="no_audio" tone="info" />}
    </div>
  );
}
