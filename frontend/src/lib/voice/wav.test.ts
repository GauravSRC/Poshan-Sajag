import { describe, expect, it } from "vitest";
import { MAX_BYTES, MAX_SECONDS, encodeWav, resample, toMono, wavInfo } from "./wav";

const tone = (rate: number, seconds: number) =>
  Float32Array.from({ length: rate * seconds }, (_, i) => 0.5 * Math.sin((2 * Math.PI * 440 * i) / rate));

describe("WAV contract (16 kHz mono 16-bit, <= 15 s, <= 1 MB)", () => {
  it("encodes a 48 kHz stereo capture to the contract", () => {
    const mono = toMono([tone(48000, 2), tone(48000, 2)]);
    const wav = encodeWav(resample(mono, 48000));
    expect(wavInfo(wav)).toEqual({ rate: 16000, channels: 1, bits: 16, seconds: 2 });
    expect(wav.length).toBe(44 + 2 * 16000 * 2);
  });

  it("caps recordings at 15 seconds and under 1 MB", () => {
    const wav = encodeWav(resample(tone(44100, 20), 44100));
    expect(wavInfo(wav).seconds).toBe(MAX_SECONDS);
    expect(wav.length).toBeLessThan(MAX_BYTES);
  });

  it("clips samples outside -1..1", () => {
    const wav = encodeWav(Float32Array.from([2, -2, 0]));
    const v = new DataView(wav.buffer);
    expect(v.getInt16(44, true)).toBe(32767);
    expect(v.getInt16(46, true)).toBe(-32768);
  });

  it("upsamples 8 kHz input", () => {
    expect(resample(tone(8000, 1), 8000).length).toBe(16000);
  });
});
