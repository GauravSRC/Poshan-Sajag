// Demo Mode: a floating guided tour through the three hero cases and the supervisor / CDPO views.
// Each step names the demo user it needs; the tour logs in as that user (PIN 1234) when required.
import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useI18n } from "../lib/i18n/i18n";
import { login, useSession } from "../lib/session";
import { Button, Icon } from "./ui";

interface Step { user: string; path: string; hi: string; en: string }
export const TOUR: Step[] = [
  { user: "aww-07", path: "/today", hi: "सुनीता (AWC-07) की आज की सूची: प्रिया सबसे ऊपर — गंभीर (SAM)। “सूची सुनें” दबाकर हिंदी में सुनें।",
    en: "Sunita's (AWC-07) list for today: Priya is first — severe (SAM). Tap “Listen” to hear it in Hindi." },
  { user: "aww-07", path: "/child/PS-07-0001", hi: "प्रिया: आज ही NRC भेजें, ANM को हैंड-ऑफ़ गया। 48 घंटे में पूरा न हो तो CDPO + ANM को एस्केलेशन।",
    en: "Priya: refer to NRC today; hand-off sent to the ANM. Escalates to CDPO + ANM if not done in 48 h." },
  { user: "aww-07", path: "/child/PS-07-0002", hi: "आरव: WHZ अभी “सामान्य”, पर 3 माह से वज़न रुका, THR नहीं ली, बहन का SAM इतिहास — “क्यों?” दबाएँ।",
    en: "Aarav: WHZ still “normal”, but weight flat for 3 months, THR missed, sibling SAM history — tap “Why?”." },
  { user: "aww-07", path: "/child/PS-07-0005/measure", hi: "कबीर: बोलें “कबीर का वज़न सात किलो दो सौ ग्राम” (या 7.2 टाइप करें)। फ़ोन पर जाँच कहेगी — दोबारा तौलें। फिर 8.5 दर्ज करें।",
    en: "Kabir: say “कबीर का वज़न सात किलो दो सौ ग्राम” (or type 7.2). The on-phone check asks to re-weigh. Then enter 8.5." },
  { user: "sup-sec3", path: "/sector", hi: "मीना (सेक्टर 3): केंद्र तालिका — AWC-07 में 1 खुला SAM और 2 देर से; हर केंद्र की रोज़ की क्षमता तय करें।",
    en: "Meena (Sector 3): centre table — AWC-07 has 1 open SAM and 2 overdue; set each centre's daily capacity." },
  { user: "sup-sec4", path: "/sector", hi: "फ़रीदा (सेक्टर 4): AWC-12 में अंकों का झुकाव (heaping) — डेटा गुणवत्ता कम; AWC-15 में 52 घंटे पुराना रेफ़रल — एस्केलेट हुआ।",
    en: "Farida (Sector 4): AWC-12 shows digit heaping — low data quality; AWC-15 has a 52 h old referral — escalated." },
  { user: "sup-sec3", path: "/sector/linkage", hi: "रिकॉर्ड मिलान: अनिश्चित जोड़े इंसान तय करता है — वही बच्चा / अलग बच्चे।",
    en: "Record matching: uncertain pairs are decided by a person — same child / different children." },
  { user: "cdpo", path: "/block", hi: "CDPO: ब्लॉक KPI, साप्ताहिक रिपोर्ट कार्ड, नक्शा और समानता निगरानी।",
    en: "CDPO: block KPIs, weekly report card, map and equity monitor." },
];

export function DemoTour() {
  const { lang } = useI18n();
  const session = useSession();
  const nav = useNavigate();
  const loc = useLocation();
  const [i, setI] = useState<number>(() => Number(sessionStorage.getItem("ps.tour") ?? -1));
  const [busy, setBusy] = useState(false);
  const go = async (n: number) => {
    sessionStorage.setItem("ps.tour", String(n));
    setI(n);
    if (n < 0 || n >= TOUR.length) return;
    const s = TOUR[n]!;
    setBusy(true);
    try {
      if (session?.user.id !== s.user) await login(s.user, "1234");
      nav(s.path);
    } finally { setBusy(false); }
  };
  if (loc.pathname === "/login" && i < 0) return null;
  if (i < 0 || i >= TOUR.length) {
    return (
      <button type="button" onClick={() => void go(0)} data-testid="tour-start"
        aria-label={lang === "hi" ? "डेमो टूर" : "Demo tour"} title={lang === "hi" ? "डेमो टूर" : "Demo tour"}
        className="tap fixed bottom-20 right-2 z-40 flex items-center justify-center rounded-full bg-accent/90 p-2 text-white shadow-lg">
        <Icon name="play" className="h-5 w-5" />
      </button>
    );
  }
  const s = TOUR[i]!;
  return (
    <div className="fixed inset-x-2 bottom-20 z-40 mx-auto max-w-md rounded-2xl bg-navy p-3 text-white shadow-xl" role="region" aria-label="demo tour" data-testid="tour">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs opacity-80">{i + 1} / {TOUR.length}</p>
        <button type="button" className="tap -m-2" aria-label="close" onClick={() => void go(-1)}><Icon name="close" /></button>
      </div>
      <p className="text-sm">{lang === "hi" ? s.hi : s.en}</p>
      <div className="mt-2 flex justify-between gap-2">
        <Button variant="ghost" className="text-white hover:bg-white/10" disabled={i === 0 || busy} onClick={() => void go(i - 1)}>←</Button>
        {loc.pathname !== s.path && <Button variant="ghost" className="text-white hover:bg-white/10" onClick={() => void go(i)}>↻</Button>}
        <Button variant="accent" disabled={busy} onClick={() => void go(i + 1)}>{i + 1 === TOUR.length ? "✓" : "→"}</Button>
      </div>
    </div>
  );
}
