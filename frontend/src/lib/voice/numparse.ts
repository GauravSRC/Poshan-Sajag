// Spoken Hindi / Hinglish measurement parser. Mirror of backend/poshan/voice/numparse_hi.py:
// both are tested against numparse.fixtures.json. Every parse is read back for confirmation;
// the parser never saves anything itself.

export type Field = "weight" | "height" | "muac";
export type Unit = "kg" | "g" | "cm" | "mm";

const HI_0_100: Record<number, string[]> = {
  0: ["शून्य", "ज़ीरो", "जीरो"], 1: ["एक"], 2: ["दो"], 3: ["तीन"], 4: ["चार"], 5: ["पाँच", "पांच"],
  6: ["छह", "छः", "छै", "छे"], 7: ["सात"], 8: ["आठ"], 9: ["नौ"], 10: ["दस"],
  11: ["ग्यारह"], 12: ["बारह"], 13: ["तेरह"], 14: ["चौदह"], 15: ["पंद्रह", "पन्द्रह"], 16: ["सोलह"],
  17: ["सत्रह"], 18: ["अठारह"], 19: ["उन्नीस"], 20: ["बीस"],
  21: ["इक्कीस"], 22: ["बाईस"], 23: ["तेईस"], 24: ["चौबीस"], 25: ["पच्चीस"], 26: ["छब्बीस"],
  27: ["सत्ताईस"], 28: ["अट्ठाईस", "अठाईस"], 29: ["उनतीस", "उन्तीस"], 30: ["तीस"],
  31: ["इकतीस", "इकत्तीस"], 32: ["बत्तीस"], 33: ["तैंतीस", "तेंतीस"], 34: ["चौंतीस"], 35: ["पैंतीस"],
  36: ["छत्तीस"], 37: ["सैंतीस"], 38: ["अड़तीस"], 39: ["उनतालीस", "उनचालीस"], 40: ["चालीस"],
  41: ["इकतालीस"], 42: ["बयालीस"], 43: ["तैंतालीस"], 44: ["चवालीस", "चौवालीस"], 45: ["पैंतालीस"],
  46: ["छियालीस"], 47: ["सैंतालीस"], 48: ["अड़तालीस"], 49: ["उनचास"], 50: ["पचास"],
  51: ["इक्यावन"], 52: ["बावन"], 53: ["तिरेपन", "तिरपन"], 54: ["चौवन"], 55: ["पचपन"], 56: ["छप्पन"],
  57: ["सत्तावन"], 58: ["अट्ठावन"], 59: ["उनसठ"], 60: ["साठ"],
  61: ["इकसठ"], 62: ["बासठ"], 63: ["तिरसठ"], 64: ["चौंसठ"], 65: ["पैंसठ"], 66: ["छियासठ"],
  67: ["सड़सठ", "सरसठ"], 68: ["अड़सठ"], 69: ["उनहत्तर"], 70: ["सत्तर"],
  71: ["इकहत्तर"], 72: ["बहत्तर"], 73: ["तिहत्तर"], 74: ["चौहत्तर"], 75: ["पचहत्तर"], 76: ["छिहत्तर"],
  77: ["सतहत्तर"], 78: ["अठहत्तर"], 79: ["उन्यासी", "उनासी"], 80: ["अस्सी"],
  81: ["इक्यासी"], 82: ["बयासी"], 83: ["तिरासी"], 84: ["चौरासी"], 85: ["पचासी"], 86: ["छियासी"],
  87: ["सत्तासी"], 88: ["अट्ठासी"], 89: ["नवासी"], 90: ["नब्बे"],
  91: ["इक्यानबे", "इक्यानवे"], 92: ["बानबे", "बानवे"], 93: ["तिरानबे", "तिरानवे"],
  94: ["चौरानबे", "चौरानवे"], 95: ["पचानबे", "पंचानवे", "पचानवे"], 96: ["छियानबे", "छियानवे"],
  97: ["सत्तानबे", "सत्तानवे"], 98: ["अट्ठानबे", "अट्ठानवे"], 99: ["निन्यानबे", "निन्यानवे"],
};

const EN: Record<string, number> = {
  zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10,
  eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17,
  eighteen: 18, nineteen: 19, twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70,
  eighty: 80, ninety: 90,
};

const HINGLISH: Record<string, number> = {
  shunya: 0, ek: 1, do: 2, teen: 3, tin: 3, char: 4, chaar: 4, paanch: 5, panch: 5, chhah: 6, chhe: 6,
  chah: 6, saat: 7, sat: 7, aath: 8, ath: 8, nau: 9, das: 10, gyarah: 11, gyara: 11, barah: 12, bara: 12,
  terah: 13, chaudah: 14, pandrah: 15, solah: 16, satrah: 17, atharah: 18, unnis: 19, bees: 20,
  pachchis: 25, pachis: 25, tees: 30, chalis: 40, chaalis: 40, pachas: 50, pachaas: 50, saath: 60,
  sattar: 70, chhihattar: 76, assi: 80, nabbe: 90,
};

const MULT: Record<string, number> = {
  "सौ": 100, "सो": 100, hundred: 100, sau: 100, "हज़ार": 1000, "हजार": 1000, thousand: 1000,
  hazaar: 1000, hazar: 1000,
};
const FRAC_PREFIX: Record<string, number> = {
  "साढ़े": 0.5, "साढे": 0.5, sadhe: 0.5, saadhe: 0.5, "सवा": 0.25, sava: 0.25, sawa: 0.25,
  "पौने": -0.25, paune: -0.25,
};
const FRAC_WORD: Record<string, number> = {
  "डेढ़": 1.5, "डेढ": 1.5, dedh: 1.5, "ढाई": 2.5, dhai: 2.5, "आधा": 0.5, aadha: 0.5, half: 0.5,
};
const DECIMAL = ["दशमलव", "पॉइंट", "पॉइन्ट", "पोइंट", "प्वाइंट", "point", "dashamlav", "."];
const UNITS: Record<Unit, string[]> = {
  kg: ["किलो", "किलोग्राम", "केजी", "kg", "kgs", "kilo", "kilos", "kilogram", "kilograms"],
  g: ["ग्राम", "gram", "grams", "gm", "gms", "g"],
  cm: ["सेंटीमीटर", "सेन्टीमीटर", "सेमी", "सेंटी", "cm", "cms", "centimeter", "centimeters", "centimetre",
    "centimetres", "senti"],
  mm: ["मिलीमीटर", "मिमी", "मिली", "mm", "millimeter", "millimeters", "millimetre", "millimetres"],
};
export const FIELD_UNIT: Record<Field, Unit> = { weight: "kg", height: "cm", muac: "mm" };
export const RANGES: Record<Field, [number, number]> = { weight: [0.5, 40], height: [40, 130], muac: [60, 250] };

/** NFC, chandrabindu -> anusvara, nukta dropped, lower case (same as the Python norm()). */
export function norm(s: string): string {
  return s.normalize("NFC").normalize("NFD").replace(/़/g, "").normalize("NFC")
    .replace(/ँ/g, "ं").toLowerCase();
}

const WORDS = new Map<string, number>();
for (const [v, ws] of Object.entries(HI_0_100)) for (const w of ws) WORDS.set(norm(w), Number(v));
for (const [w, v] of Object.entries(EN)) WORDS.set(w, v);
for (const [w, v] of Object.entries(HINGLISH)) WORDS.set(w, v);
const normMap = (m: Record<string, number>) => new Map(Object.entries(m).map(([k, v]) => [norm(k), v]));
const MULT_N = normMap(MULT);
const FRAC_PREFIX_N = normMap(FRAC_PREFIX);
const FRAC_WORD_N = normMap(FRAC_WORD);
const DECIMAL_N = new Set(DECIMAL.map(norm));
const UNIT_N = new Map<string, Unit>();
for (const [u, ws] of Object.entries(UNITS) as [Unit, string[]][]) for (const w of ws) UNIT_N.set(norm(w), u);
const EN_WORDS = new Set(Object.keys(EN));

export function tokenize(text: string): string[] {
  let s = norm(text).replace(/[०-९]/g, (d) => String(d.charCodeAt(0) - 0x0966));
  s = s.replace(/(\d),(\d)/g, "$1.$2");
  s = s.replace(/(\d)([^\d\s.])/g, "$1 $2");
  s = s.replace(/([^\d\s.])(\d)/g, "$1 $2");
  s = s.replace(/(?<!\d)\.|\.(?!\d)/g, " . ");
  s = s.replace(/[,;:!?।॥"'()[\]/-]/g, " ");
  return s.split(/\s+/).filter(Boolean);
}

interface Tok { kind: "num" | "mult" | "frac" | "fracword" | "dec" | "unit" | "other"; value: number; unit?: Unit; raw: string; digits: string }

export function classify(tokens: string[]): Tok[] {
  return tokens.map((t): Tok => {
    if (/^\d+(\.\d+)?$/.test(t)) return { kind: "num", value: Number(t), raw: t, digits: t };
    if (DECIMAL_N.has(t)) return { kind: "dec", value: 0, raw: t, digits: "" };
    const u = UNIT_N.get(t);
    if (u) return { kind: "unit", value: 0, unit: u, raw: t, digits: "" };
    const m = MULT_N.get(t);
    if (m !== undefined) return { kind: "mult", value: m, raw: t, digits: "" };
    const f = FRAC_PREFIX_N.get(t);
    if (f !== undefined) return { kind: "frac", value: f, raw: t, digits: "" };
    const fw = FRAC_WORD_N.get(t);
    if (fw !== undefined) return { kind: "fracword", value: fw, raw: t, digits: "" };
    const w = WORDS.get(t);
    if (w !== undefined) return { kind: "num", value: w, raw: t, digits: String(Math.trunc(w)) };
    return { kind: "other", value: 0, raw: t, digits: "" };
  });
}

export interface Quantity { value: number; unit: Unit | null }

function readInt(toks: Tok[], i: number): [number | null, number] {
  let frac = 0;
  if (toks[i]?.kind === "frac") { frac = toks[i]!.value; i++; }
  let v: number;
  const t = toks[i];
  if (t?.kind === "fracword") { v = t.value; i++; }
  else if (t?.kind === "num") {
    v = t.value; i++;
    const n = toks[i];
    if (n && n.kind === "num" && v >= 20 && v % 10 === 0 && v < 100 && n.value < 10 && !n.digits.includes(".")
        && EN_WORDS.has(toks[i - 1]!.raw)) { v += n.value; i++; }
  } else if (t?.kind === "mult" && frac !== 0) { v = 1; }
  else return [null, i];
  v += frac;
  let total = 0;
  while (toks[i]?.kind === "mult") {
    const mult = toks[i]!.value; i++;
    v *= mult;
    const k = toks[i]?.kind;
    if (k === "num" || k === "frac" || k === "fracword") {
      const [nxt, j] = readInt(toks, i);
      if (nxt !== null && nxt < mult) { total += v; v = nxt; i = j; }
    }
  }
  return [total + v, i];
}

function readQuantity(toks: Tok[], i: number): [number | null, number] {
  const first = readInt(toks, i);
  let v = first[0];
  i = first[1];
  if (v === null) return [null, i];
  if (toks[i]?.kind === "dec") {
    let j = i + 1;
    let digs = "";
    while (toks[j]?.kind === "num" && !toks[j]!.digits.includes(".")) {
      const d = toks[j]!.digits;
      if (d.length === 1 || !digs) {
        digs += d; j++;
        if (d.length > 1) break;
      } else break;
    }
    if (digs) { if (v === Math.trunc(v)) v = Number(`${Math.trunc(v)}.${digs}`); i = j; }
  }
  return [v, i];
}

export function quantities(text: string): Quantity[] {
  const toks = classify(tokenize(text));
  const out: Quantity[] = [];
  let i = 0;
  while (i < toks.length) {
    const k = toks[i]!.kind;
    if (k === "num" || k === "frac" || k === "fracword" || k === "mult") {
      const [v, j0] = k !== "mult" ? readQuantity(toks, i) : [toks[i]!.value, i + 1];
      if (v === null) { i++; continue; }
      let j = j0;
      let unit: Unit | null = null;
      if (toks[j]?.kind === "unit") { unit = toks[j]!.unit!; j++; }
      out.push({ value: v, unit });
      i = j;
    } else i++;
  }
  return out;
}

export interface ParseResult {
  ok: boolean; field: Field | null; value: number | null; unit: Unit | null;
  reason: "no_number" | "ambiguous" | "out_of_range" | null; readback_hi: string | null;
  source: "parser" | "llm"; confirm: true;
}

const CONV: Record<string, number> = { "kg>kg": 1, "g>kg": 0.001, "cm>cm": 1, "mm>cm": 0.1, "cm>mm": 10, "mm>mm": 1 };
function toUnit(q: Quantity, target: Unit): number | null {
  if (!q.unit) return null;
  const f = CONV[`${q.unit}>${target}`];
  return f === undefined ? null : q.value * f;
}

function inferField(qs: Quantity[]): Field | null {
  const units = new Set(qs.map((q) => q.unit).filter(Boolean));
  if (units.has("kg") || units.has("g")) return "weight";
  if (units.has("mm")) return "muac";
  if (units.has("cm")) return "height";
  return null;
}

function weight(qs: Quantity[]): number | null {
  if (qs.length === 1) { const q = qs[0]!; return q.unit === null || q.unit === "kg" ? q.value : toUnit(q, "kg"); }
  if (qs.length === 2) {
    const [a, b] = qs as [Quantity, Quantity];
    if ((a.unit === null || a.unit === "kg") && (b.unit === "g" || (b.unit === null && a.unit === "kg" && b.value >= 50)))
      return a.value + b.value / 1000;
  }
  return null;
}

function length(qs: Quantity[], target: "cm" | "mm"): number | null {
  if (qs.length === 1) {
    const q = qs[0]!;
    if (q.unit === null) return target === "mm" && q.value < 30 ? q.value * 10 : q.value;
    return toUnit(q, target);
  }
  if (qs.length === 2) {
    const [a, b] = qs as [Quantity, Quantity];
    if (a.unit === "cm" && (b.unit === "mm" || b.unit === null) && b.value < 10) {
      const cm = a.value + b.value / 10;
      return target === "cm" ? cm : cm * 10;
    }
  }
  return null;
}

const round = (v: number, d: number) => Math.round(v * 10 ** d) / 10 ** d;

/** Parse a spoken measurement. `field`: weight (kg), height (cm) or muac (mm). */
export function parse(text: string, field: Field | null = null): ParseResult {
  const base = { source: "parser" as const, confirm: true as const, readback_hi: null };
  const qs = quantities(text);
  if (!qs.length) return { ...base, ok: false, field, value: null, unit: null, reason: "no_number" };
  const f = field ?? inferField(qs);
  if (f === null) {
    const q = qs[0]!;
    return { ...base, ok: qs.length === 1, field: null, value: round(q.value, 3), unit: q.unit,
      reason: qs.length === 1 ? null : "ambiguous" };
  }
  const target = FIELD_UNIT[f];
  let value = f === "weight" ? weight(qs) : length(qs, f === "height" ? "cm" : "mm");
  if (value === null) return { ...base, ok: false, field: f, value: null, unit: target, reason: "ambiguous" };
  value = round(value, f === "weight" ? 2 : 1);
  const [lo, hi] = RANGES[f];
  const inRange = value >= lo && value <= hi;
  return { ...base, ok: inRange, field: f, value, unit: target, reason: inRange ? null : "out_of_range",
    readback_hi: readbackHi(value, target) };
}

const DIGIT_HI: Record<number, string> = Object.fromEntries(Object.entries(HI_0_100).map(([k, v]) => [k, v[0]!]));
const UNIT_HI: Record<Unit, string> = { kg: "किलो", g: "ग्राम", cm: "सेंटीमीटर", mm: "मिलीमीटर" };

export function intToHi(n: number): string {
  if (n < 0) return "ऋण " + intToHi(-n);
  if (n <= 99) return DIGIT_HI[n]!;
  if (n < 1000) {
    const h = Math.floor(n / 100), r = n % 100;
    const head = `${DIGIT_HI[h]} सौ`;
    return r === 0 ? head : `${head} ${DIGIT_HI[r]}`;
  }
  const th = Math.floor(n / 1000), r = n % 1000;
  const head = `${intToHi(th)} हज़ार`;
  return r === 0 ? head : `${head} ${intToHi(r)}`;
}

export function numberToHi(v: number): string {
  const s = v.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
  if (!s.includes(".")) return intToHi(Number(s));
  const [whole, frac] = s.split(".") as [string, string];
  return `${intToHi(Number(whole))} दशमलव ` + [...frac].map((d) => DIGIT_HI[Number(d)]).join(" ");
}

export function readbackHi(value: number, unit: Unit): string {
  return `${numberToHi(value)} ${UNIT_HI[unit]}`;
}
