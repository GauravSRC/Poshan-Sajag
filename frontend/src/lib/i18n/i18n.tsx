// Hindi by default, English toggle; font-size toggle. Preferences are kept in localStorage.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import en from "./en.json";
import hi from "./hi.json";

export type Lang = "hi" | "en";
type Dict = Record<string, string>;
const DICTS: Record<Lang, Dict> = { hi, en };
export const FONT_SIZES = [16, 18, 20] as const;

export function translate(lang: Lang, key: string, vars?: Record<string, string | number>): string {
  const s = DICTS[lang][key] ?? DICTS.hi[key] ?? key;
  return vars ? s.replace(/\{(\w+)\}/g, (_, k: string) => String(vars[k] ?? `{${k}}`)) : s;
}

interface Ctx {
  lang: Lang; setLang: (l: Lang) => void; font: number; setFont: (n: number) => void;
  t: (key: string, vars?: Record<string, string | number>) => string;
  /** pick the Hindi or English variant of a bilingual API field */
  pick: (hiText: string | null | undefined, enText: string | null | undefined) => string;
}
const I18n = createContext<Ctx | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem("ps.lang") as Lang) || "hi");
  const [font, setFontState] = useState<number>(() => Number(localStorage.getItem("ps.font")) || 16);
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.style.setProperty("--base-font", `${font}px`);
  }, [lang, font]);
  const setLang = useCallback((l: Lang) => { localStorage.setItem("ps.lang", l); setLangState(l); }, []);
  const setFont = useCallback((n: number) => { localStorage.setItem("ps.font", String(n)); setFontState(n); }, []);
  const value = useMemo<Ctx>(() => ({
    lang, setLang, font, setFont,
    t: (k, v) => translate(lang, k, v),
    pick: (h, e) => (lang === "en" ? e || h || "" : h || e || ""),
  }), [lang, font, setLang, setFont]);
  return <I18n.Provider value={value}>{children}</I18n.Provider>;
}

export function useI18n(): Ctx {
  const c = useContext(I18n);
  if (!c) throw new Error("useI18n outside provider");
  return c;
}
