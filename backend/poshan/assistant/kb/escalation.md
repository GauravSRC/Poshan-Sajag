# When to escalate (Poshan Sajag decision table, paraphrased)

## esc-01 | SAM referral not completed in 48 hours
source: Poshan Sajag decision table (backend/poshan/actions/decision_table.yaml), prototype
url: https://wcd.nic.in/
tags: escalate nrc referral 48 hours cdpo anm sam
hi: NRC रेफ़रल 48 घंटे में पूरा न हो तो ऐप अपने आप CDPO और ANM को सूचना भेजता है। परिवार मना करे तो कारण लिखें और सुपरवाइज़र को बताएँ — रेफ़रल रद्द न करें।
en: If an NRC referral is not completed within 48 hours, the app alerts the CDPO and ANM automatically. If the family refuses, record the reason and tell the supervisor — do not cancel the referral.

## esc-02 | Two missed visits
source: Poshan Sajag decision table, prototype
url: https://wcd.nic.in/
tags: escalate missed visit twice supervisor not done
hi: एक ही काम दो बार "नहीं हुआ" दर्ज हो तो सुपरवाइज़र को सूचना जाती है, ताकि वे मदद कर सकें।
en: If the same task is marked "not done" twice, the supervisor is alerted so they can help.

## esc-03 | The worker cannot change the tier or the action
source: Poshan Sajag responsible-AI rules (docs/RESPONSIBLE_AI.md)
url: https://wcd.nic.in/
tags: tier action change override skip nrc cannot
hi: बच्चे की श्रेणी (SAM/MAM आदि) WHO के नियमों से तय होती है और सुरक्षा वाले काम (जैसे NRC रेफ़रल) को सहायक नहीं बदल सकता। असहमति हो तो सुपरवाइज़र या ANM से बात करें।
en: The child's tier (SAM/MAM etc.) follows the WHO rules, and the assistant cannot change safety actions such as an NRC referral. If you disagree, talk to the supervisor or ANM.

## esc-04 | Medicines and diagnosis go to the ANM/MO
source: Poshan Sajag responsible-AI rules (docs/RESPONSIBLE_AI.md)
url: https://nhm.gov.in/
tags: medicine dose diagnosis anm mo refer
hi: दवा, उसकी मात्रा या बीमारी का निदान ANM या चिकित्सा अधिकारी ही बताते हैं। ऐसे सवाल ANM से पूछें।
en: Medicines, doses and diagnosis come only from the ANM or medical officer. Ask the ANM such questions.
