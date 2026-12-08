# 5-minute demo

**Before:** reset demo data (Responsible AI → Reset, admin). Log in as `aww-07` once while online. PIN is `1234`.
Say first: "Everything you see is synthetic data."

| Time | Click | Say |
|---|---|---|
| 0:00 | Login screen | "The worker has five registers and apps. We give her one list." |
| 0:30 | `सुनीता` → **सूची सुनें** | "Five children, ranked, read aloud in Hindi." |
| 1:00 | **प्रिया** | "Severe by WHO rules, not by AI. Refer today; the ANM already has the hand-off." |
| 1:30 | Back → **आरव** → **क्यों?** | "Still 'normal' today. Weight flat three months, ration missed twice, sister had SAM." |
| 2:00 | **हो गया** | "One task, one tap, and the follow-up is scheduled." |
| 2:20 | **कबीर** → measure; turn on airplane mode; speak or type "कबीर का वज़न सात किलो दो सौ ग्राम"; confirm | "No network. The phone itself says: 1.2 kg less than last month, weigh again." |
| 3:00 | **दोबारा तौलें** → 8.5 → save; go online | "Saved on the phone, then synced." |
| 3:20 | Log in `फ़रीदा` (Sector 4) | "AWC-12 rounds weights to .0/.5. AWC-15 has a referral 52 hours old, escalated." |
| 3:50 | `/impact` sliders | "These are assumptions a pilot must measure." |
| 4:20 | `/responsible-ai` → switch AI ranking off and on | "Rules still work with the AI off. And here is where we miss our fairness target." |
| 4:50 | `/evidence` | "Every figure is live from the artifacts." |

The round play button runs the same cases as a guided tour.

## Optional: voice (about 1 minute)
| Click | Say or show |
|---|---|
| `सुनीता` → **आरव** → **🎙 बोलकर पूछें** | Ask "आरव का वज़न क्यों रुका है", correct the text if needed, send; the answer is read aloud |
| **आरव** → measure → microphone | Say "आरव का वज़न आठ किलो एक सौ ग्राम"; nothing is saved until ✓ and then save |
| `फ़रीदा` (Sector 4) → `/sector/integrity` → AWC-12 | "A reason to check, not an accusation." |
| Admin → Responsible AI → **Verify audit chain**, then switch a service off | The fallback takes over |

Test the microphone on the demo device beforehand. On a phone connected to a laptop, see
[DEPLOY](DEPLOY.md#voice-on-a-phone-from-your-laptop).

## If something fails
| Failure | Do this |
|---|---|
| No internet | Use a phone that already logged in; the list, cards and measurement work offline. Or run `scripts/dev.ps1` on the laptop |
| Cloud API asleep | Wait about a minute on `/ready`; meanwhile show screenshots in `docs/screenshots/` |
| Speech provider fails or noisy room | Type the sentence in the box under the microphone button |
| LLM fails | The assistant falls back to template answers on its own |
| Microphone button says it needs a secure address | Open the `https` address, or type |
| Data already changed | Reset demo data |
