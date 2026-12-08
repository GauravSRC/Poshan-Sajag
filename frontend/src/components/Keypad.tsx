// Large numeric keypad (no OS keyboard needed; works with gloves and on low-end phones).
import { useI18n } from "../lib/i18n/i18n";

export function Keypad({ value, onChange, decimals = true }: { value: string; onChange: (v: string) => void; decimals?: boolean }) {
  const { t } = useI18n();
  const press = (k: string) => {
    if (k === "⌫") return onChange(value.slice(0, -1));
    if (k === ".") return decimals && !value.includes(".") ? onChange(value ? `${value}.` : "0.") : undefined;
    if (value.replace(".", "").length >= 5) return;
    const [, frac] = value.split(".");
    if (frac !== undefined && frac.length >= 2) return;
    onChange(value === "0" ? k : value + k);
  };
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", decimals ? "." : "", "0", "⌫"];
  return (
    <div className="grid grid-cols-3 gap-2" role="group" aria-label="keypad">
      {keys.map((k, i) =>
        k ? (
          <button key={i} type="button" onClick={() => press(k)} aria-label={k === "⌫" ? t("common.back") : k}
            className="tap rounded-xl bg-slate-100 py-3 text-2xl font-semibold text-slate-900 active:bg-slate-300">{k}</button>
        ) : <span key={i} />,
      )}
    </div>
  );
}
