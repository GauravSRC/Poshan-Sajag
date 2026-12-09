import { describe, expect, it, vi } from "vitest";
import { listScript } from "../../features/aww/Today";
import type { TodayList } from "../api/types";
import { textLang } from "./recorder";
import { sentences } from "./speak";

vi.mock("../session", () => ({ useSession: () => null }));

const child = (rank: number, name_hi: string, name_en: string) => ({
  rank, child: { name_hi, name_en }, tier: { tier_hi: "ध्यान दें", tier_en: "Watch" },
  action: { text_hi: "परिवार से हाल पूछें", text_en: "Ask the family how things are" },
});
const list = { items: [child(1, "आरव", "Aarav"), child(2, "माही", "Mahi"), child(3, "अनन्या", "Ananya"), child(4, "इशिता", "Ishita")] } as unknown as TodayList;

describe("read-aloud pieces", () => {
  it.each(["hi", "en"] as const)("reads the list in %s as one whole piece per child", (lang) => {
    const parts = sentences(listScript(list, lang));
    expect(parts).toHaveLength(5); // introduction + four children
    expect(parts[1]).toContain(lang === "hi" ? "आरव" : "Aarav");
    expect(parts[4]).toContain(lang === "hi" ? "इशिता" : "Ishita");
    for (const p of parts) expect(textLang(p)).toBe(lang === "hi" ? "hi-IN" : "en-IN");
  });

  it("cuts a long answer only between sentences", () => {
    const s = "बच्चे का वज़न 8.5 किलो है।";
    const parts = sentences(Array(40).fill(s).join(" "), 100);
    expect(parts.length).toBeGreaterThan(1);
    for (const p of parts) { expect(p.length).toBeLessThanOrEqual(100); expect(p.endsWith("है।")).toBe(true); }
    expect(parts.join(" ")).toBe(Array(40).fill(s).join(" "));
  });
});
