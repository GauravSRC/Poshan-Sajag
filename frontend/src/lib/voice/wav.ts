// Client-side WAV encoding for /voice/asr: 16 kHz, mono, 16-bit PCM, at most 15 s and 1 MB.
// Encoding in the browser means the server needs no ffmpeg.

export const TARGET_RATE = 16000;
export const MAX_SECONDS = 15;
export const MAX_BYTES = 1_000_000;

/** Mix channels to mono by averaging. */
export function toMono(channels: Float32Array[]): Float32Array {
  if (channels.length === 1) return channels[0]!;
  const n = channels[0]!.length;
  const out = new Float32Array(n);
  for (const ch of channels) for (let i = 0; i < n; i++) out[i]! += ch[i]! / channels.length;
  return out;
}

/** Downsample with a simple box filter (averaging) — adequate for speech at 16 kHz. */
export function resample(input: Float32Array, fromRate: number, toRate = TARGET_RATE): Float32Array {
  if (fromRate === toRate) return input;
  if (fromRate < toRate) {
    // upsample by linear interpolation (rare: some devices record at 8 kHz)
    const ratio = fromRate / toRate;
    const out = new Float32Array(Math.floor(input.length / ratio));
    for (let i = 0; i < out.length; i++) {
      const x = i * ratio;
      const i0 = Math.floor(x);
      const i1 = Math.min(i0 + 1, input.length - 1);
      out[i] = input[i0]! + (input[i1]! - input[i0]!) * (x - i0);
    }
    return out;
  }
  const ratio = fromRate / toRate;
  const out = new Float32Array(Math.floor(input.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) sum += input[j]!;
    out[i] = sum / Math.max(1, end - start);
  }
  return out;
}

/** Wrap float samples (-1..1) as a 16-bit PCM WAV. Truncates to MAX_SECONDS. */
export function encodeWav(samples: Float32Array, rate = TARGET_RATE): Uint8Array {
  const n = Math.min(samples.length, Math.floor(MAX_SECONDS * rate));
  const buf = new ArrayBuffer(44 + n * 2);
  const v = new DataView(buf);
  const str = (o: number, s: string) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  str(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); str(8, "WAVE");
  str(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]!));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Uint8Array(buf);
}

/** Parse the header back (used by tests and as a client-side guard before upload). */
export function wavInfo(bytes: Uint8Array): { rate: number; channels: number; bits: number; seconds: number } {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const tag = (o: number) => String.fromCharCode(...bytes.slice(o, o + 4));
  if (tag(0) !== "RIFF" || tag(8) !== "WAVE") throw new Error("not_wav");
  const channels = v.getUint16(22, true), rate = v.getUint32(24, true), bits = v.getUint16(34, true);
  const dataLen = v.getUint32(40, true);
  return { rate, channels, bits, seconds: dataLen / (rate * channels * (bits / 8)) };
}
