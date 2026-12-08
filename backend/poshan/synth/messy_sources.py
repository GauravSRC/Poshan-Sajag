"""Fictional name pools and the "messiness" that real multi-source exports show.

Each child appears in 3-6 source systems with independent spellings, scripts, date formats and
centre codes. The hidden `true_child_id` is kept only so linkage can be evaluated.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date

import numpy as np

# Latin:Devanagari pairs. Common given names; any resemblance to real people is coincidental.
GIRLS = [s.split(":") for s in (
    "Priya:प्रिया Sana:सना Ananya:अनन्या Anjali:अंजलि Neha:नेहा Khushi:खुशी Riya:रिया Kavya:काव्या "
    "Aditi:अदिति Shivani:शिवानी Muskan:मुस्कान Sakshi:साक्षी Nandini:नंदिनी Radha:राधा Gauri:गौरी "
    "Isha:ईशा Jyoti:ज्योति Kajal:काजल Lakshmi:लक्ष्मी Meera:मीरा Nisha:निशा Payal:पायल Rani:रानी "
    "Sonam:सोनम Tanvi:तन्वी Vaishnavi:वैष्णवी Aarohi:आरोही Diya:दीया Ishita:इशिता Komal:कोमल "
    "Mahi:माही Palak:पलक Ruchi:रुचि Simran:सिमरन Tanya:तान्या Anushka:अनुष्का Bhoomi:भूमि "
    "Chandni:चाँदनी Gunjan:गुंजन Himani:हिमानी Mansi:मानसी Pari:परी Rashmi:रश्मि Shreya:श्रेया "
    "Swati:स्वाति Varsha:वर्षा Yashika:याशिका Zoya:ज़ोया Aaliya:आलिया Ayesha:आयशा Rukhsar:रुख़सार "
    "Nazia:नाज़िया Pooja:पूजा Roshni:रोशनी Suhani:सुहानी Vidhi:विधि"
).split()]
BOYS = [s.split(":") for s in (
    "Aarav:आरव Kabir:कबीर Arjun:अर्जुन Rohan:रोहन Aditya:आदित्य Vivek:विवेक Rahul:राहुल Amit:अमित "
    "Ankit:अंकित Deepak:दीपक Gaurav:गौरव Harsh:हर्ष Ishaan:ईशान Karan:करण Krishna:कृष्णा Manish:मनीष "
    "Nikhil:निखिल Om:ओम Raj:राज Sachin:सचिन Shivam:शिवम Sumit:सुमित Tarun:तरुण Uday:उदय "
    "Vikas:विकास Yash:यश Ayush:आयुष Dev:देव Himanshu:हिमांशु Jatin:जतिन Kunal:कुणाल Mohit:मोहित "
    "Naveen:नवीन Pankaj:पंकज Ravi:रवि Saurabh:सौरभ Vishal:विशाल Aryan:आर्यन Akash:आकाश "
    "Ritesh:रितेश Anuj:अनुज Chandan:चंदन Dhruv:ध्रुव Kartik:कार्तिक Aman:अमन Arman:अरमान "
    "Faizan:फ़ैज़ान Imran:इमरान Rehan:रेहान Sahil:साहिल Zaid:ज़ैद Laksh:लक्ष Shaurya:शौर्य "
    "Ansh:अंश Reyansh:रेयांश Veer:वीर"
).split()]
MOTHERS = [s.split(":") for s in (
    "Rekha:रेखा Geeta:गीता Seema:सीमा Anita:अनीता Kavita:कविता Mamta:ममता Poonam:पूनम Rinki:रिंकी "
    "Savita:सविता Usha:उषा Asha:आशा Babita:बबीता Chanda:चंदा Durga:दुर्गा Guddi:गुड्डी Hema:हेमा "
    "Indu:इंदु Kusum:कुसुम Lalita:ललिता Manju:मंजू Neelam:नीलम Pinki:पिंकी Rita:रीता Sarita:सरिता "
    "Shobha:शोभा Sushma:सुषमा Vandana:वंदना Sangeeta:संगीता Reshma:रेशमा Shabana:शबाना "
    "Nasreen:नसरीन Sultana:सुल्ताना Farzana:फ़रज़ाना Archana:अर्चना Bindu:बिंदु Mala:माला "
    "Pushpa:पुष्पा Saroj:सरोज Kanchan:कंचन Preeti:प्रीति"
).split()]
FATHERS = [s.split(":") for s in (
    "Ramesh:रमेश Suresh:सुरेश Mahesh:महेश Dinesh:दिनेश Rajesh:राजेश Mukesh:मुकेश Rakesh:राकेश "
    "Santosh:संतोष Manoj:मनोज Anil:अनिल Sunil:सुनील Vinod:विनोद Ashok:अशोक Pramod:प्रमोद "
    "Rajendra:राजेंद्र Shyam:श्याम Mohan:मोहन Sohan:सोहन Kamlesh:कमलेश Brijesh:बृजेश Umesh:उमेश "
    "Ajay:अजय Vijay:विजय Sanjay:संजय Pappu:पप्पू Raju:राजू Munna:मुन्ना Salim:सलीम Rashid:राशिद "
    "Javed:जावेद Shakeel:शकील Naresh:नरेश Lalit:ललित Dharmendra:धर्मेंद्र Jitendra:जितेंद्र "
    "Pradeep:प्रदीप Sandeep:संदीप Arvind:अरविंद Govind:गोविंद Shankar:शंकर"
).split()]
SURNAMES = [s.split(":") for s in (
    "Yadav:यादव Patel:पटेल Maurya:मौर्य Singh:सिंह Gupta:गुप्ता Prajapati:प्रजापति Pal:पाल "
    "Rajbhar:राजभर Chauhan:चौहान Verma:वर्मा Bind:बिंद Nishad:निषाद Saroj:सरोज Kushwaha:कुशवाहा "
    "Ansari:अंसारी Khan:ख़ान Sonkar:सोनकर Mishra:मिश्रा Pandey:पांडेय Tiwari:तिवारी Jaiswal:जायसवाल"
).split()]


@dataclass(frozen=True)
class Name:
    latin: str
    deva: str


def pick(rng: np.random.Generator, pool: list[list[str]]) -> Name:
    lat, dev = pool[int(rng.integers(len(pool)))]
    return Name(lat, dev)


_VOWEL_SWAPS = [("aa", "a"), ("ee", "i"), ("oo", "u"), ("i", "ee"), ("u", "oo"), ("v", "w"), ("sh", "s"),
                ("ksh", "x"), ("ph", "f"), ("z", "j"), ("y", "i"), ("ya", "ia")]


def latin_variant(rng: np.random.Generator, name: str, typo_rate: float) -> str:
    """A plausible alternative Latin spelling (vowel length, v/w, sh/s, dropped final a, typo)."""
    s = name.lower()
    r = rng.random()
    if r < 0.45:
        options = [(a, b) for a, b in _VOWEL_SWAPS if a in s]
        if options:
            a, b = options[int(rng.integers(len(options)))]
            idx = s.find(a)
            s = s[:idx] + b + s[idx + len(a):]
    elif r < 0.55 and s.endswith("a") and len(s) > 4:
        s = s[:-1]
    elif r < 0.62 and s.startswith("a") and not s.startswith("aa"):
        s = "a" + s
    if rng.random() < typo_rate and len(s) > 3:
        i = int(rng.integers(1, len(s) - 1))
        if rng.random() < 0.5:
            s = s[:i] + s[i + 1:]
        else:
            s = s[:i] + s[i + 1] + s[i] + s[i + 2:]
    return s.capitalize()


def phone_number(rng: np.random.Generator) -> str:
    return str(int(rng.choice([6, 7, 8, 9]))) + "".join(str(int(d)) for d in rng.integers(0, 10, 9))


def phone_hash(phone: str | None) -> str | None:
    if not phone:
        return None
    return hashlib.sha256(("poshan-sajag-demo-salt:" + phone).encode()).hexdigest()[:16]


def fmt_dob(d: date, style: str) -> str:
    if style == "iso":
        return d.isoformat()
    if style == "dmy_slash":
        return d.strftime("%d/%m/%Y")
    if style == "dmy_dash":
        return d.strftime("%d-%m-%Y")
    if style == "year":
        return str(d.year)
    raise ValueError(style)


def swap_day_month(d: date) -> str:
    """Day-month swapped dd-mm-yyyy string (only meaningful when day <= 12)."""
    return f"{d.month:02d}-{d.day:02d}-{d.year}"


AWC_STYLES = {
    "pt": lambda n: f"AWC-{n:02d}",
    "frs": lambda n: f"{n:02d}",
    "ekavach": lambda n: f"VNS/SJP/AWC{n:02d}",
    "uwin": lambda n: f"AWC {n}",
}
