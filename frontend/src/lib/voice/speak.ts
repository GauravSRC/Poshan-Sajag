// Speak Hindi text: server TTS (Sarvam/Bhashini, cached by text hash in the Cache API) with the
// browser's speechSynthesis as the fallback (offline, no keys, or provider failure).
import { api, isOfflineError } from "../api/client";
import { speakOnDevice } from "./recorder";

const CACHE = "ps-tts-v1";
let current: HTMLAudioElement | null = null;

async function hash(text: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].slice(0, 12).map((b) => b.toString(16).padStart(2, "0")).join("");
}

export type SpeakVia = "server" | "cache" | "browser" | "none";

export async function speak(text: string): Promise<SpeakVia> {
  stopSpeaking();
  const url = `/tts-cache/${await hash(text)}.wav`;
  const store = "caches" in globalThis ? await caches.open(CACHE).catch(() => null) : null;
  const hit = await store?.match(url);
  if (hit) return play(await hit.blob(), "cache", text);
  if (navigator.onLine) {
    try {
      const r = await api.tts(text);
      if (r instanceof Blob) {
        await store?.put(url, new Response(r, { headers: { "content-type": "audio/wav" } }));
        return play(r, "server", text);
      }
    } catch (e) {
      if (!isOfflineError(e)) console.warn("tts", e);
    }
  }
  return speakOnDevice(text) ? "browser" : "none";
}

async function play(blob: Blob, via: SpeakVia, text: string): Promise<SpeakVia> {
  const a = new Audio(URL.createObjectURL(blob));
  current = a;
  a.onended = () => URL.revokeObjectURL(a.src);
  try {
    await a.play();
    return via;
  } catch {
    return speakOnDevice(text) ? "browser" : "none";
  }
}

export function stopSpeaking(): void {
  current?.pause();
  current = null;
  if ("speechSynthesis" in globalThis) speechSynthesis.cancel();
}
