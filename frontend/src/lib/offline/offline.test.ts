import { describe, expect, it } from "vitest";
import en from "../i18n/en.json";
import hi from "../i18n/hi.json";
import { translate } from "../i18n/i18n";
import { open, seal, sessionKey } from "./crypto";
import { backoff } from "./sync";

describe("identity cache encryption (AES-GCM, key from the session)", () => {
  it("round-trips JSON and uses a fresh IV each time", async () => {
    const k = await sessionKey("token-a");
    const v = { name_hi: "प्रिया", mother: "Kanchan", growth: [7.7, 7.9] };
    const a = await seal(k, v), b = await seal(k, v);
    expect(Buffer.from(a.iv).equals(Buffer.from(b.iv))).toBe(false);
    expect(new TextDecoder().decode(a.data)).not.toContain("Kanchan");
    expect(await open(k, a)).toEqual(v);
  });
  it("cannot be read with another session's key", async () => {
    const s = await seal(await sessionKey("token-a"), { x: 1 });
    expect(await open(await sessionKey("token-b"), s)).toBeNull();
  });
});

describe("outbox backoff", () => {
  it("doubles from 2 s and caps at 5 min", () => {
    expect([1, 2, 3, 4].map(backoff)).toEqual([2000, 4000, 8000, 16000]);
    expect(backoff(20)).toBe(300_000);
  });
});

describe("i18n dictionaries", () => {
  it("Hindi and English have the same keys and placeholders", () => {
    expect(Object.keys(en).sort()).toEqual(Object.keys(hi).sort());
    const ph = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join();
    for (const k of Object.keys(hi)) expect(ph((en as Record<string, string>)[k]!), k).toBe(ph((hi as Record<string, string>)[k]!));
  });
  it("fills placeholders and falls back to Hindi, then the key", () => {
    expect(translate("hi", "sync.pending", { n: 2 })).toBe("2 बदलाव भेजने बाकी");
    expect(translate("en", "today.overdue", { n: 3 })).toBe("3 day(s) late");
    expect(translate("en", "no.such.key")).toBe("no.such.key");
  });
});
