// One utterance, end to end: server speech-to-text, then the phone's own recognition, then typing.
// Everything external is injected, so each failure path is tested without a microphone or a network.

import type { AsrResult, ParsedNumber } from "../api/types";
import type { VoiceCode } from "./messages";

export const STT_TIMEOUT_MS = 8000;

export interface Recorder {
  /** resolves when recording ends: the stop button, or the 15 s limit */
  ended: Promise<{ wav: Uint8Array; seconds: number }>;
  stop: () => void;
}

export interface CaptureDeps {
  online: boolean;
  secureContext: boolean;
  serverConfigured: boolean;
  record: () => Promise<Recorder>;
  transcribe: (wav: Uint8Array, signal: AbortSignal) => Promise<AsrResult>;
  deviceAvailable: () => boolean;
  deviceRecognise: () => Promise<string>;
  timeoutMs?: number;
}

export type CapturePhase =
  | { phase: "permission" }
  | { phase: "recording"; stop: () => void }
  | { phase: "working" }
  | { phase: "device"; after: VoiceCode | null };

export interface CaptureResult {
  /** null: nothing usable was heard, the worker types instead */
  text: string | null;
  parsed: ParsedNumber | null;
  via: "server" | "device" | null;
  /** what went wrong on the way, most recent last */
  notices: VoiceCode[];
}

export function micErrorCode(e: unknown): VoiceCode {
  const name = (e as { name?: string } | null)?.name ?? "";
  if (name === "NotAllowedError" || name === "SecurityError" || name === "PermissionDeniedError") return "mic_denied";
  if (name === "NotFoundError" || name === "DevicesNotFoundError" || name === "OverconstrainedError") return "no_mic";
  return "mic_busy";
}

export function deviceErrorCode(e: unknown): VoiceCode {
  const m = e instanceof Error ? e.message : String(e);
  if (m === "not-allowed" || m === "service-not-allowed") return "mic_denied";
  if (m === "audio-capture") return "no_mic";
  if (m === "no-speech" || m === "no speech" || m === "aborted") return "empty";
  if (m === "network") return "offline";
  if (m === "timeout") return "timeout";
  return "provider_error";
}

function serverErrorCode(e: unknown): VoiceCode {
  const err = e as { name?: string; status?: number } | null;
  if (err?.name === "TimeoutError" || err?.name === "AbortError") return "timeout";
  if (err?.status === 429) return "rate_limited";
  if (e instanceof TypeError) return "offline";
  return "provider_error";
}

function reasonCode(reason: string | null | undefined): VoiceCode {
  if (reason === "not_configured" || reason === "timeout" || reason === "empty") return reason;
  return "provider_error";
}

/** Reject after `ms` even if the promise ignores the abort signal. */
export function withTimeout<T>(run: (signal: AbortSignal) => Promise<T>, ms: number): Promise<T> {
  const ctl = new AbortController();
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => {
      ctl.abort();
      reject(Object.assign(new Error("timeout"), { name: "TimeoutError" }));
    }, ms);
    run(ctl.signal).then(
      (v) => { clearTimeout(timer); resolve(v); },
      (e: unknown) => { clearTimeout(timer); reject(e); },
    );
  });
}

export async function captureSpeech(deps: CaptureDeps, onPhase: (p: CapturePhase) => void): Promise<CaptureResult> {
  const notices: VoiceCode[] = [];
  const fail = (): CaptureResult => ({ text: null, parsed: null, via: null, notices });

  // browsers block both recording and recognition outside a secure context
  if (!deps.secureContext) { notices.push("insecure"); return fail(); }

  if (!deps.online) notices.push("offline");
  else if (!deps.serverConfigured) notices.push("not_configured");
  else {
    onPhase({ phase: "permission" });
    let recorder: Recorder;
    try {
      recorder = await deps.record();
    } catch (e) {
      notices.push(micErrorCode(e));
      return fail(); // the same microphone would fail for on-device recognition too
    }
    onPhase({ phase: "recording", stop: recorder.stop });
    const { wav, seconds } = await recorder.ended;
    if (seconds <= 0) notices.push("empty");
    else {
      onPhase({ phase: "working" });
      try {
        const r = await withTimeout((signal) => deps.transcribe(wav, signal), deps.timeoutMs ?? STT_TIMEOUT_MS);
        if (!r.use_browser && r.text?.trim()) return { text: r.text.trim(), parsed: r.parsed, via: "server", notices };
        notices.push(r.use_browser ? reasonCode(r.reason) : "empty");
      } catch (e) {
        notices.push(serverErrorCode(e));
      }
    }
  }

  if (!deps.deviceAvailable()) { notices.push("no_device_speech"); return fail(); }
  onPhase({ phase: "device", after: notices.at(-1) ?? null });
  try {
    const text = (await deps.deviceRecognise()).trim();
    if (text) return { text, parsed: null, via: "device", notices };
    notices.push("empty");
  } catch (e) {
    notices.push(deviceErrorCode(e));
  }
  return fail();
}
