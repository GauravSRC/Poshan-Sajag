// Microphone capture -> 16 kHz mono WAV, plus the browser fallbacks (webkitSpeechRecognition and
// speechSynthesis, both hi-IN). The server decides the provider chain; when it answers
// `use_browser: true`, the app recognises or speaks on the device instead.

import { MAX_SECONDS, encodeWav, resample, toMono } from "./wav";

export interface Recording { wav: Uint8Array; seconds: number }

/** Record until stop() is called or MAX_SECONDS pass. Uses a ScriptProcessor for broad device support. */
export async function startRecording(): Promise<{ stop: () => Promise<Recording> }> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  const ctx = new AudioContext();
  const source = ctx.createMediaStreamSource(stream);
  const proc = ctx.createScriptProcessor(4096, 1, 1);
  const chunks: Float32Array[] = [];
  let total = 0;
  const limit = MAX_SECONDS * ctx.sampleRate;
  let resolveAuto: (() => void) | null = null;
  const autoStopped = new Promise<void>((r) => { resolveAuto = r; });
  proc.onaudioprocess = (e) => {
    if (total >= limit) { resolveAuto?.(); return; }
    const data = new Float32Array(e.inputBuffer.getChannelData(0));
    chunks.push(data);
    total += data.length;
  };
  source.connect(proc);
  proc.connect(ctx.destination);

  let finished: Promise<Recording> | null = null;
  const finish = async (): Promise<Recording> => {
    proc.disconnect(); source.disconnect();
    stream.getTracks().forEach((t) => t.stop());
    const rate = ctx.sampleRate;
    await ctx.close();
    const all = new Float32Array(total);
    let o = 0;
    for (const c of chunks) { all.set(c, o); o += c.length; }
    const wav = encodeWav(resample(toMono([all]), rate));
    return { wav, seconds: Math.min(MAX_SECONDS, total / rate) };
  };
  const stop = () => (finished ??= finish());
  void autoStopped.then(stop);
  return { stop };
}

type SpeechRecognitionCtor = new () => {
  lang: string; interimResults: boolean; maxAlternatives: number;
  onresult: ((e: { results: { 0: { 0: { transcript: string } } } }) => void) | null;
  onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null; start(): void;
};

export function browserAsrAvailable(): boolean {
  const w = globalThis as unknown as Record<string, unknown>;
  return typeof w.SpeechRecognition === "function" || typeof w.webkitSpeechRecognition === "function";
}

/** On-device recognition (Chrome on Android sends audio to the platform recogniser). */
export function recogniseOnDevice(): Promise<string> {
  const w = globalThis as unknown as Record<string, SpeechRecognitionCtor | undefined>;
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  if (!Ctor) return Promise.reject(new Error("speech recognition unavailable"));
  return new Promise((resolve, reject) => {
    const rec = new Ctor();
    rec.lang = "hi-IN"; rec.interimResults = false; rec.maxAlternatives = 1;
    let done = false;
    rec.onresult = (e) => { done = true; resolve(e.results[0][0].transcript); };
    rec.onerror = (e) => { done = true; reject(new Error(e.error)); };
    rec.onend = () => { if (!done) reject(new Error("no speech")); };
    rec.start();
  });
}

/** Speak with the browser (hi-IN voice when the device has one). */
export function speakOnDevice(text: string): boolean {
  if (!("speechSynthesis" in globalThis)) return false;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "hi-IN";
  const voice = speechSynthesis.getVoices().find((v) => v.lang.toLowerCase().startsWith("hi"));
  if (voice) u.voice = voice;
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
  return true;
}
