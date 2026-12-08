# How Poshan Sajag decides (paraphrased from our own docs)

## app-01 | Why a child is on today's list
source: Poshan Sajag model card (docs/MODEL_CARD.md)
url: https://wcd.nic.in/
tags: why list rising risk forecast reasons today
hi: सूची में बच्चा इसलिए है क्योंकि या तो वह अभी SAM/MAM है (WHO नियम), या उसका वज़न-रुझान, छूटा THR, हाल की बीमारी या अनुपस्थिति मिलकर अगले 60 दिन में कमज़ोर होने का बढ़ा ख़तरा दिखाते हैं। कारण बच्चे के अपने आँकड़ों से लिखे जाते हैं।
en: A child is on the list either because they are SAM/MAM now (WHO rules), or because their weight trend, missed THR, recent illness or absence together show a higher chance of becoming wasted in the next 60 days. The reasons come from the child's own records.

## app-02 | Rising risk is a forecast, not a diagnosis
source: Poshan Sajag model card (docs/MODEL_CARD.md)
url: https://wcd.nic.in/
tags: forecast not diagnosis rising risk uncertain synthetic
hi: "बढ़ता ख़तरा" एक अनुमान है, निदान नहीं। यह मॉडल अभी काल्पनिक (synthetic) आँकड़ों पर जाँचा गया है; असली प्रदर्शन पायलट में मापा जाना है। अंतिम फ़ैसला कार्यकर्ता और ANM का है।
en: "Rising risk" is a forecast, not a diagnosis. The model has only been tested on synthetic data so far; real performance must be measured in a pilot. The final decision is the worker's and the ANM's.

## app-03 | Weight stuck for months
source: ICDS growth monitoring and promotion; WHO Child Growth Standards
url: https://www.who.int/tools/child-growth-standards
tags: weight flat stuck months not gaining growth faltering
hi: छोटे बच्चे का वज़न हर माह बढ़ना चाहिए। कई महीने एक ही वज़न रहना (वृद्धि रुकना) चेतावनी है, भले अभी बच्चा MAM न हो। खाना, बीमारी और THR के बारे में पूछें।
en: A young child's weight should go up every month. The same weight for several months (growth faltering) is a warning even if the child is not yet MAM. Ask about feeding, illness and THR.

## app-04 | Suspicious readings and re-weighing
source: Poshan Sajag data-quality guard (docs/DATA.md)
url: https://wcd.nic.in/
tags: reweigh suspicious reading data quality scale wrong
hi: अगर नया वज़न पिछली बार से बहुत अलग हो, तो ऐप पहले दोबारा वज़न लेने को कहता है। इससे ग़लत रीडिंग के आधार पर ग़लत काम नहीं होता। सेवा कभी नहीं रोकी जाती।
en: If a new weight is very different from last time, the app first asks for a re-weigh, so no action is taken on a wrong reading. A service is never withheld.
