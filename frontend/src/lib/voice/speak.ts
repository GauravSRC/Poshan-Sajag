// Speak Hindi or English text: server TTS (Sarvam/Bhashini, cached by text hash in the Cache API) with the
// browser's speechSynthesis as the fallback (offline, no keys, or provider failure).
import { api, isOfflineError } from "../api/client";
import { withTimeout } from "./capture";
import { deviceVoices, speakOnDevice } from "./recorder";

const CACHE = "ps-tts-v1";
let current: HTMLAudioElement | null = null;

async function hash(text: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].slice(0, 12).map((b) => b.toString(16).padStart(2, "0")).join("");
}

export type SpeakVia = "server" | "cache" | "browser" | "none";

const TTS_TIMEOUT_MS = 8000;
const MAX_CHARS = 400; // far inside the providers' limits, and quick enough for the server's time budget
let generation = 0;
let finishCurrent: (() => void) | null = null;

/** One piece per line (the list has one line per child); a long line is cut only between sentences. */
export function sentences(text: string, max = MAX_CHARS): string[] {
  const out: string[] = [];
  for (const line of text.split(/\n+/).map((l) => l.trim()).filter(Boolean)) {
    let piece = "";
    for (const part of line.length > max ? line.split(/(?<=[।!?]|\D\.)\s+/) : [line]) {
      if (piece && piece.length + part.length + 1 > max) { out.push(piece); piece = part; }
      else piece = piece ? `${piece} ${part}` : part;
    }
    if (piece) out.push(piece);
  }
  return out;
}

/** The audio for one piece, from the cache or the server; null means the device has to say it. */
async function clip(text: string): Promise<{ blob: Blob; via: "server" | "cache" } | null> {
  const url = `/tts-cache/${await hash(text)}.wav`;
  const store = "caches" in globalThis ? await caches.open(CACHE).catch(() => null) : null;
  const hit = await store?.match(url);
  if (hit) return { blob: await hit.blob(), via: "cache" };
  if (navigator.onLine) {
    try {
      const r = await withTimeout((signal) => api.tts(text, signal), TTS_TIMEOUT_MS);
      if (r instanceof Blob) {
        await store?.put(url, new Response(r, { headers: { "content-type": "audio/wav" } }));
        return { blob: r, via: "server" };
      }
    } catch (e) {
      if (!isOfflineError(e)) console.warn("tts", e);
    }
  }
  return null;
}

/** Speak `text` piece by piece. `onEnd` fires once: when playback finishes, is stopped or never starts. */
export async function speak(text: string, onEnd?: () => void): Promise<SpeakVia> {
  stopSpeaking();
  const mine = generation;
  let ended = false;
  const end = () => { if (!ended) { ended = true; onEnd?.(); } };
  finishCurrent = end;
  const stale = () => mine !== generation; // stopped, or something newer started, while we were fetching
  const parts = sentences(text);

  // the rest of the text on the device, so that one reading does not switch voices back and forth
  const device = async (from: number): Promise<SpeakVia> => {
    const voices = await deviceVoices();
    if (stale()) return "browser";
    if (speakOnDevice(parts.slice(from), voices, end)) return "browser";
    end();
    return "none";
  };

  const playFrom = async (i: number, ready: ReturnType<typeof clip>): Promise<SpeakVia> => {
    const got = await ready;
    if (stale()) return got?.via ?? "browser";
    if (!got) return device(i);
    const next = i + 1 < parts.length ? clip(parts[i + 1]!) : null; // fetched while this one plays
    const a = new Audio(URL.createObjectURL(got.blob));
    current = a;
    a.onended = () => {
      URL.revokeObjectURL(a.src);
      if (stale()) return;
      if (next) void playFrom(i + 1, next);
      else end();
    };
    try {
      await a.play();
      return got.via;
    } catch {
      return stale() ? got.via : device(i);
    }
  };

  if (!parts.length) { end(); return "none"; }
  return playFrom(0, clip(parts[0]!));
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
