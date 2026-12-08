// "नहीं हो पाया" -> परिवार बाहर / बच्चा बीमार / मना किया / अन्य
import { useState } from "react";
import { useI18n } from "../lib/i18n/i18n";
import { Button, Modal } from "./ui";

export type MissReason = "away" | "sick" | "refused" | "other";

export function ReasonPicker({ onPick, onClose }: { onPick: (r: MissReason, note?: string) => void; onClose: () => void }) {
  const { t } = useI18n();
  const [note, setNote] = useState("");
  return (
    <Modal title={t("reason.pick")} onClose={onClose}>
      <div className="grid grid-cols-2 gap-2">
        {(["away", "sick", "refused", "other"] as const).map((r) => (
          <Button key={r} variant="outline" onClick={() => onPick(r, note || undefined)} data-testid={`reason-${r}`}>{t(`reason.${r}`)}</Button>
        ))}
      </div>
      <label className="mt-3 block text-sm">
        {t("reason.note")}
        <input value={note} maxLength={280} onChange={(e) => setNote(e.target.value)}
          className="mt-1 w-full rounded-lg border border-slate-300 p-2" />
      </label>
    </Modal>
  );
}
