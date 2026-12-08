import { describe, expect, it, vi } from "vitest";
import type { AsrResult } from "../api/types";
import { captureSpeech, withTimeout, type CaptureDeps, type CapturePhase } from "./capture";
import { mentionedChild } from "./childMatch";
import { VOICE_MESSAGES, type VoiceCode } from "./messages";

const heard = (text: string | null, extra: Partial<AsrResult> = {}): AsrResult =>
  ({ text, provider: text ? "mock" : null, use_browser: text === null, parsed: null, fallbacks: [], ...extra });
const named = (name: string) => Object.assign(new Error(name), { name });

function deps(over: Partial<CaptureDeps> = {}): CaptureDeps {
  return {
    online: true,
    secureContext: true,
    serverConfigured: true,
    record: async () => ({ ended: Promise.resolve({ wav: new Uint8Array(44), seconds: 2 }), stop: () => {} }),
    transcribe: async () => heard("आठ किलो"),
    deviceAvailable: () => true,
    deviceRecognise: async () => "नौ किलो",
    ...over,
  };
}
const run = async (over: Partial<CaptureDeps> = {}) => {
  const phases: CapturePhase["phase"][] = [];
  const result = await captureSpeech(deps(over), (p) => phases.push(p.phase));
  return { ...result, phases };
};
const noDevice: Partial<CaptureDeps> = { deviceAvailable: () => false };

describe("voice capture: success", () => {
  it("records, then returns the server transcript", async () => {
    const r = await run();
    expect(r).toMatchObject({ text: "आठ किलो", via: "server", notices: [] });
    expect(r.phases).toEqual(["permission", "recording", "working"]);
  });
});

describe("voice capture: failures that go straight to typing", () => {
  it.each<[string, Partial<CaptureDeps>, VoiceCode]>([
    ["insecure context", { secureContext: false }, "insecure"],
    ["permission denied", { record: async () => Promise.reject(named("NotAllowedError")) }, "mic_denied"],
    ["no microphone", { record: async () => Promise.reject(named("NotFoundError")) }, "no_mic"],
    ["microphone busy", { record: async () => Promise.reject(named("NotReadableError")) }, "mic_busy"],
  ])("%s", async (_label, over, code) => {
    const device = vi.fn(async () => "x");
    const r = await run({ ...over, deviceRecognise: device });
    expect(r).toMatchObject({ text: null, notices: [code] });
    expect(device).not.toHaveBeenCalled();
  });
});

describe("voice capture: server failures fall back to the phone, then typing", () => {
  const cases: [string, Partial<CaptureDeps>, VoiceCode][] = [
    ["offline", { online: false }, "offline"],
    ["missing credentials known up front", { serverConfigured: false }, "not_configured"],
    ["missing credentials reported by the server", { transcribe: async () => heard(null, { reason: "not_configured" }) }, "not_configured"],
    ["provider error", { transcribe: async () => heard(null, { reason: "provider_error" }) }, "provider_error"],
    ["provider timeout", { transcribe: async () => heard(null, { reason: "timeout" }) }, "timeout"],
    ["empty transcript from the provider", { transcribe: async () => heard(null, { reason: "empty" }) }, "empty"],
    ["blank transcript", { transcribe: async () => heard("  ", { use_browser: false }) }, "empty"],
    ["request fails on the network", { transcribe: async () => Promise.reject(new TypeError("fetch failed")) }, "offline"],
    ["server error", { transcribe: async () => Promise.reject(Object.assign(new Error("500"), { status: 500 })) }, "provider_error"],
    ["rate limited", { transcribe: async () => Promise.reject(Object.assign(new Error("429"), { status: 429 })) }, "rate_limited"],
    ["no answer within the limit", { transcribe: () => new Promise<AsrResult>(() => {}), timeoutMs: 20 }, "timeout"],
    ["nothing recorded", { record: async () => ({ ended: Promise.resolve({ wav: new Uint8Array(0), seconds: 0 }), stop: () => {} }) }, "empty"],
  ];
  it.each(cases)("%s: phone recognition answers", async (_label, over, code) => {
    const r = await run(over);
    expect(r).toMatchObject({ text: "नौ किलो", via: "device", notices: [code] });
  });
  it.each(cases)("%s: no phone recognition, so type", async (_label, over, code) => {
    const r = await run({ ...over, ...noDevice });
    expect(r).toMatchObject({ text: null, notices: [code, "no_device_speech"] });
  });
});

describe("voice capture: the phone's recogniser fails too", () => {
  it.each<[string, VoiceCode]>([
    ["not-allowed", "mic_denied"], ["audio-capture", "no_mic"], ["no-speech", "empty"],
    ["network", "offline"], ["timeout", "timeout"], ["language-not-supported", "provider_error"],
  ])("%s", async (error, code) => {
    const r = await run({ serverConfigured: false, deviceRecognise: async () => Promise.reject(new Error(error)) });
    expect(r).toMatchObject({ text: null, notices: ["not_configured", code] });
  });
});

describe("messages and limits", () => {
  it("every code has a Hindi and an English message", () => {
    for (const m of Object.values(VOICE_MESSAGES)) {
      expect(m.hi).toMatch(/[ऀ-ॿ]/);
      expect(m.en).toMatch(/[a-z]/i);
    }
  });
  it("withTimeout aborts and rejects", async () => {
    let aborted = false;
    await expect(withTimeout((signal) => new Promise(() => { signal.onabort = () => { aborted = true; }; }), 10))
      .rejects.toMatchObject({ name: "TimeoutError" });
    expect(aborted).toBe(true);
  });
});

describe("which child was named", () => {
  const aarav = { id: "2", name_hi: "आरव", name_en: "Aarav" };
  const kabir = { id: "5", name_hi: "कबीर कुमार", name_en: "Kabir Kumar" };
  const roster = [aarav, kabir];
  it("recognises the child on screen in either script", () => {
    expect(mentionedChild("आरव का वज़न आठ किलो", aarav, roster).kind).toBe("current");
    expect(mentionedChild("aarav ka weight 8 kg", aarav, roster).kind).toBe("current");
  });
  it("flags another child's name", () => {
    expect(mentionedChild("कबीर का वज़न सात किलो", aarav, roster)).toMatchObject({ kind: "other", children: [kabir] });
  });
  it("accepts a reading with no name", () => {
    expect(mentionedChild("सात किलो दो सौ ग्राम", aarav, roster).kind).toBe("none");
  });
});
