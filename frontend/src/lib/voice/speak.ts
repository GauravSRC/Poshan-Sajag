// Speak Hindi text: server TTS (Sarvam/Bhashini, cached by text hash in the Cache API) with the
// browser's speechSynthesis as the fallback (offline, no keys, or provider failure).
import { api, isOfflineError } from "../api/client";
import { withTimeout } from "./capture";
import { speakOnDevice } from "./recorder";

const CACHE = "ps-tts-v1";
let current: HTMLAudioElement | null = null;

async function hash(text: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].slice(0, 12).map((b) => b.toString(16).padStart(2, "0")).join("");
}

export type SpeakVia = "server" | "cache" | "browser" | "none";

const TTS_TIMEOUT_MS = 8000;
let generation = 0;
let finishCurrent: (() => void) | null = null;

/** Speak `text`. `onEnd` fires once: when playback finishes, is stopped or never starts. */
export async function speak(text: string, onEnd?: () => void): Promise<SpeakVia> {
  stopSpeaking();
  const mine = generation;
  let ended = false;
  const end = () => { if (!ended) { ended = true; onEnd?.(); } };
  finishCurrent = end;
  const stale = () => mine !== generation; // stopped, or something newer started, while we were fetching
  const url = `/tts-cache/${await hash(text)}.wav`;
  const store = "caches" in globalThis ? await caches.open(CACHE).catch(() => null) : null;
  const hit = await store?.match(url);
  if (hit) {
    const blob = await hit.blob();
    return stale() ? "cache" : play(blob, "cache", text, end);
  }
  if (navigator.onLine) {
    try {
      const r = await withTimeout((signal) => api.tts(text, signal), TTS_TIMEOUT_MS);
      if (r instanceof Blob) {
        await store?.put(url, new Response(r, { headers: { "content-type": "audio/wav" } }));
        return stale() ? "server" : play(r, "server", text, end);
      }
    } catch (e) {
      if (!isOfflineError(e)) console.warn("tts", e);
    }
  }
  return stale() ? "browser" : device(text, end);
}

function device(text: string, end: () => void): SpeakVia {
  if (speakOnDevice(text, end)) return "browser";
  end();
  return "none";
}

async function play(blob: Blob, via: SpeakVia, text: string, end: () => void): Promise<SpeakVia> {
  const a = new Audio(URL.createObjectURL(blob));
  current = a;
  a.onended = () => { URL.revokeObjectURL(a.src); end(); };
  try {
    await a.play();
    return via;
  } catch {
    return device(text, end);
  }
}

export function stopSpeaking(): void {
  generation += 1;
  current?.pause();
  current = null;
  if ("speechSynthesis" in globalThis) speechSynthesis.cancel();
  const finish = finishCurrent;
  finishCurrent = null;
  finish?.();
}
