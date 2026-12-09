// Microphone capture -> 16 kHz mono WAV, plus the browser fallbacks (webkitSpeechRecognition and
// speechSynthesis, both hi-IN). The server decides the provider chain; when it answers
// `use_browser: true`, the app recognises or speaks on the device instead.

import { MAX_SECONDS, encodeWav, resample, toMono } from "./wav";

export interface Recording { wav: Uint8Array; seconds: number }

const PERMISSION_TIMEOUT_MS = 20_000;
const FIRST_AUDIO_WAIT_MS = 1500;

/** getUserMedia that cannot hang: an ignored permission prompt counts as "not allowed". */
function openMicrophone(): Promise<MediaStream> {
  const media = navigator.mediaDevices;
  if (!media?.getUserMedia) return Promise.reject(Object.assign(new Error("no microphone api"), { name: "NotFoundError" }));
  return new Promise((resolve, reject) => {
    let gaveUp = false;
    const timer = setTimeout(() => {
      gaveUp = true;
      reject(Object.assign(new Error("permission timeout"), { name: "NotAllowedError" }));
    }, PERMISSION_TIMEOUT_MS);
    media.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } }).then(
      (stream) => {
        clearTimeout(timer);
        if (gaveUp) stream.getTracks().forEach((t) => t.stop());
        else resolve(stream);
      },
      (e: unknown) => { clearTimeout(timer); reject(e); },
    );
  });
}

/** Record until stop() is called or MAX_SECONDS pass. Uses a ScriptProcessor for broad device support.
 *  Resolves once audio is arriving, so that "listening" is not shown before the first words can be captured. */
export async function startRecording(): Promise<{ ended: Promise<Recording>; stop: () => void }> {
  const stream = await openMicrophone();
  const ctx = new AudioContext();
  void ctx.resume();
  const source = ctx.createMediaStreamSource(stream);
  const proc = ctx.createScriptProcessor(4096, 1, 1);
  const chunks: Float32Array[] = [];
  let total = 0;
  let stopped = false;
  const limit = MAX_SECONDS * ctx.sampleRate;

  let done: (r: Recording) => void = () => {};
  const ended = new Promise<Recording>((r) => { done = r; });
  const stop = () => {
    if (stopped) return;
    stopped = true;
    clearTimeout(timer);
    proc.disconnect(); source.disconnect();
    stream.getTracks().forEach((t) => t.stop());
    const rate = ctx.sampleRate;
    void ctx.close();
    const all = new Float32Array(Math.min(total, limit));
    let o = 0;
    for (const c of chunks) {
      const part = c.subarray(0, all.length - o);
      all.set(part, o);
      o += part.length;
    }
    done({ wav: encodeWav(resample(toMono([all]), rate)), seconds: all.length / rate });
  };
  // a timer as well as the sample count: a suspended audio context delivers no samples at all
  const timer = setTimeout(stop, MAX_SECONDS * 1000);
  let flowing: () => void = () => {};
  const live = new Promise<void>((r) => { flowing = r; });
  proc.onaudioprocess = (e) => {
    if (stopped) return;
    flowing();
    const data = new Float32Array(e.inputBuffer.getChannelData(0));
    chunks.push(data);
    total += data.length;
    if (total >= limit) stop();
  };
  source.connect(proc);
  proc.connect(ctx.destination);
  await Promise.race([live, new Promise<void>((r) => setTimeout(r, FIRST_AUDIO_WAIT_MS))]);
  return { ended, stop };
}

type SpeechRecognitionCtor = new () => {
  lang: string; interimResults: boolean; maxAlternatives: number;
  onresult: ((e: { results: { 0: { 0: { transcript: string } } } }) => void) | null;
  onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null; start(): void; abort?(): void;
};

export function browserAsrAvailable(): boolean {
  const w = globalThis as unknown as Record<string, unknown>;
  return typeof w.SpeechRecognition === "function" || typeof w.webkitSpeechRecognition === "function";
}

/** On-device recognition (Chrome on Android sends audio to the platform recogniser). */
export function recogniseOnDevice(timeoutMs = MAX_SECONDS * 1000): Promise<string> {
  const w = globalThis as unknown as Record<string, SpeechRecognitionCtor | undefined>;
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  if (!Ctor) return Promise.reject(new Error("speech recognition unavailable"));
  return new Promise((resolve, reject) => {
    const rec = new Ctor();
    rec.lang = "hi-IN"; rec.interimResults = false; rec.maxAlternatives = 1;
    let done = false;
    const finish = (fn: () => void) => { if (!done) { done = true; clearTimeout(timer); fn(); } };
    const timer = setTimeout(() => finish(() => { rec.abort?.(); reject(new Error("timeout")); }), timeoutMs);
    rec.onresult = (e) => finish(() => resolve(e.results[0][0].transcript));
    rec.onerror = (e) => finish(() => reject(new Error(e.error)));
    rec.onend = () => finish(() => reject(new Error("no speech")));
    try {
      rec.start();
    } catch (e) {
      finish(() => reject(e as Error));
    }
  });
}

/** hi-IN for Devanagari text, en-IN for anything else. */
export const textLang = (text: string): "hi-IN" | "en-IN" => (/[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN");

/** The device's voices; some browsers fill the list a moment after the first request. */
export async function deviceVoices(waitMs = 1000): Promise<SpeechSynthesisVoice[]> {
  if (!("speechSynthesis" in globalThis)) return [];
  const now = speechSynthesis.getVoices();
  if (now.length || !("addEventListener" in speechSynthesis)) return now;
  await new Promise<void>((resolve) => {
    const done = () => { clearTimeout(timer); resolve(); };
    const timer = setTimeout(done, waitMs);
    speechSynthesis.addEventListener("voiceschanged", done, { once: true });
  });
  return speechSynthesis.getVoices();
}

/** Speak sentences with the browser, one utterance each, in a voice of the text's own language. False when
 * the device has voices but none for that language: such a voice would spell the text out letter by letter. */
export function speakOnDevice(sentences: string[], voices: SpeechSynthesisVoice[], onEnd?: () => void): boolean {
  if (!("speechSynthesis" in globalThis) || !sentences.length) return false;
  const utterances: SpeechSynthesisUtterance[] = [];
  for (const text of sentences) {
    const lang = textLang(text);
    const tag = (v: SpeechSynthesisVoice) => v.lang.toLowerCase().replace("_", "-");
    const voice = voices.find((v) => tag(v) === lang.toLowerCase()) ?? voices.find((v) => tag(v).startsWith(lang.slice(0, 2)));
    if (!voice && voices.length) return false;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang;
    if (voice) u.voice = voice;
    utterances.push(u);
  }
  if (onEnd) {
    utterances[utterances.length - 1]!.onend = () => onEnd();
    for (const u of utterances) u.onerror = () => onEnd();
  }
  speechSynthesis.cancel();
  for (const u of utterances) speechSynthesis.speak(u); // the browser queues them in order
  return true;
}
