// A voice or answer failure, always in both Hindi and English.
import { VOICE_MESSAGES, type VoiceCode } from "../lib/voice/messages";

export function VoiceNotice({ code, tone = "error" }: { code: VoiceCode; tone?: "error" | "info" }) {
  const m = VOICE_MESSAGES[code];
  return (
    <div className={`rounded-lg p-2 text-sm ${tone === "error" ? "bg-red-50 text-red-900" : "bg-amber-50 text-amber-900"}`} role="alert" data-testid={`voice-${code}`}>
      <p className="font-semibold" lang="hi">{m.hi}</p>
      <p lang="en">{m.en}</p>
    </div>
  );
}
