"""Fixed patient sentences for Dawa Samjho, in Hindi, Marathi and English.

Every word a patient hears comes from here, filled only with values from the prescription line (name as printed,
slots, amount, food rule, days). Nothing is machine-translated and nothing adds advice. Numbers are written as words
so every voice reads them the same way. Tamil and Bengali are not offered until a native reviewer signs them off.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .rx_counter import RxLine

PatientLang = Literal["hi", "mr", "en"]
LANGS: tuple[PatientLang, ...] = ("hi", "mr", "en")

_HI_NUM = {1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पाँच", 6: "छह", 7: "सात", 8: "आठ", 9: "नौ", 10: "दस",
           11: "ग्यारह", 12: "बारह", 14: "चौदह", 15: "पंद्रह", 20: "बीस", 21: "इक्कीस", 28: "अट्ठाईस", 30: "तीस",
           45: "पैंतालीस", 60: "साठ", 90: "नब्बे"}
_MR_NUM = {1: "एक", 2: "दोन", 3: "तीन", 4: "चार", 5: "पाच", 6: "सहा", 7: "सात", 8: "आठ", 9: "नऊ", 10: "दहा",
           11: "अकरा", 12: "बारा", 14: "चौदा", 15: "पंधरा", 20: "वीस", 21: "एकवीस", 28: "अठ्ठावीस", 30: "तीस",
           45: "पंचेचाळीस", 60: "साठ", 90: "नव्वद"}
_EN_NUM = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
           10: "ten", 11: "eleven", 12: "twelve", 14: "fourteen", 15: "fifteen", 20: "twenty", 21: "twenty one",
           28: "twenty eight", 30: "thirty", 45: "forty five", 60: "sixty", 90: "ninety"}
_NUMS = {"hi": _HI_NUM, "mr": _MR_NUM, "en": _EN_NUM}
_FRACTIONS = {"hi": {0.5: "आधी", 1.5: "डेढ़", 2.5: "ढाई"}, "mr": {0.5: "अर्धी", 1.5: "दीड", 2.5: "अडीच"},
              "en": {0.5: "half a", 1.5: "one and a half", 2.5: "two and a half"}}


def num(n: float, lang: str) -> str:
    if n in _FRACTIONS[lang]:
        return _FRACTIONS[lang][n]
    if float(n).is_integer() and int(n) in _NUMS[lang]:
        return _NUMS[lang][int(n)]
    return str(int(n)) if float(n).is_integer() else str(n)


SLOT_WORDS = {
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम", "night": "रात", "bedtime": "सोने से पहले"},
    "mr": {"morning": "सकाळी", "afternoon": "दुपारी", "evening": "संध्याकाळी", "night": "रात्री", "bedtime": "झोपण्यापूर्वी"},
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening", "night": "night", "bedtime": "at bedtime"},
}
FOOD_WORDS = {
    "hi": {"after": "खाने के बाद", "before": "खाने से पहले", "empty": "खाली पेट"},
    "mr": {"after": "जेवणानंतर", "before": "जेवणापूर्वी", "empty": "उपाशीपोटी"},
    "en": {"after": "after food", "before": "before food", "empty": "on an empty stomach"},
}
_AND = {"hi": "और", "mr": "आणि", "en": "and"}
PURPOSE = {
    "fever_pain": {"hi": "बुखार और दर्द की दवा", "mr": "ताप आणि दुखण्यावरचे औषध", "en": "for fever and pain"},
    "pain": {"hi": "दर्द की दवा", "mr": "दुखण्यावरचे औषध", "en": "for pain"},
    "fluids": {"hi": "शरीर में पानी की कमी पूरी करने के लिए", "mr": "शरीरातील पाण्याची कमतरता भरून काढण्यासाठी",
               "en": "to replace lost body fluids"},
    "allergy": {"hi": "एलर्जी की दवा", "mr": "ॲलर्जीवरचे औषध", "en": "for allergy"},
    "acidity": {"hi": "एसिडिटी की दवा", "mr": "ॲसिडिटीवरचे औषध", "en": "for acidity"},
    "sugar": {"hi": "शुगर (डायबिटीज़) की दवा", "mr": "शुगर (मधुमेह) वरचे औषध", "en": "for blood sugar (diabetes)"},
    "bp": {"hi": "बीपी (ब्लड प्रेशर) की दवा", "mr": "बीपी (रक्तदाब) वरचे औषध", "en": "for blood pressure"},
    "antibiotic": {"hi": "एंटीबायोटिक, यानी संक्रमण की दवा", "mr": "अँटिबायोटिक, म्हणजे जंतुसंसर्गावरचे औषध",
                   "en": "an antibiotic, for infection"},
    "vomiting": {"hi": "उल्टी रोकने की दवा", "mr": "उलटी थांबवण्याचे औषध", "en": "to stop vomiting"},
    "cough": {"hi": "खाँसी की दवा", "mr": "खोकल्यावरचे औषध", "en": "for cough"},
    "cold": {"hi": "सर्दी-ज़ुकाम की दवा", "mr": "सर्दी-पडशावरचे औषध", "en": "for a cold"},
}
_UNIT = {
    "hi": {"tablet": ("गोली", "गोली"), "capsule": ("कैप्सूल", "कैप्सूल"), "ml": ("ml", "ml"), "spoon": ("चम्मच", "चम्मच"),
           "puff": ("पफ़", "पफ़"), "drop": ("बूँद", "बूँद"), "sachet": ("पैकेट", "पैकेट")},
    "mr": {"tablet": ("गोळी", "गोळ्या"), "capsule": ("कॅप्सूल", "कॅप्सूल"), "ml": ("ml", "ml"), "spoon": ("चमचा", "चमचे"),
           "puff": ("पफ", "पफ"), "drop": ("थेंब", "थेंब"), "sachet": ("पाकीट", "पाकिटे")},
    "en": {"tablet": ("tablet", "tablets"), "capsule": ("capsule", "capsules"), "ml": ("ml", "ml"),
           "spoon": ("spoon", "spoons"), "puff": ("puff", "puffs"), "drop": ("drop", "drops"), "sachet": ("sachet", "sachets")},
}
_CONDITION = {
    "hi": {"fever": "सिर्फ़ बुखार होने पर", "pain": "सिर्फ़ दर्द होने पर", "needed": "सिर्फ़ ज़रूरत पड़ने पर"},
    "mr": {"fever": "फक्त ताप आल्यावर", "pain": "फक्त दुखत असेल तेव्हा", "needed": "फक्त गरज असेल तेव्हा"},
    "en": {"fever": "only when you have fever", "pain": "only when you have pain", "needed": "only when needed"},
}

# Lines that do not depend on a medicine. {name} and {n} are filled by the caller.
PHRASES: dict[str, dict[str, str]] = {
    "intro": {"hi": "ये बातें आपकी पर्ची से पढ़कर सुनाई जा रही हैं। यह डॉक्टर की नई सलाह नहीं है।",
              "mr": "ही माहिती तुमच्या चिठ्ठीवरून वाचून सांगत आहोत. हा डॉक्टरांचा नवीन सल्ला नाही.",
              "en": "This is read from your prescription. It is not new advice from a doctor."},
    "ask": {"hi": "अब आप अपने शब्दों में बताइए, {name} कब और कैसे लेनी है?",
            "mr": "आता तुमच्या शब्दांत सांगा, {name} कधी आणि कसे घ्यायचे?",
            "en": "Now tell me in your own words: when and how do you take {name}?"},
    "correct": {"hi": "बिल्कुल सही।", "mr": "अगदी बरोबर.", "en": "That's right."},
    "partial": {"hi": "काफ़ी हद तक सही। यह हिस्सा एक बार फिर सुनिए।", "mr": "बऱ्यापैकी बरोबर. हा भाग पुन्हा एकदा ऐका.",
                "en": "Nearly right. Listen to this part once more."},
    "first_miss": {"hi": "थोड़ा अलग है। एक बार फिर सुनिए।", "mr": "थोडं वेगळं आहे. पुन्हा एकदा ऐका.",
                   "en": "That's a little different. Listen once more."},
    "calm_replay": {"hi": "कोई बात नहीं। आराम से फिर सुनते हैं।", "mr": "काही हरकत नाही. शांतपणे पुन्हा ऐकूया.",
                    "en": "No problem. Let's hear it again, slowly."},
    "unclear": {"hi": "माफ़ कीजिए, साफ़ सुनाई नहीं दिया। एक बार फिर बोलिए।", "mr": "माफ करा, नीट ऐकू आलं नाही. पुन्हा एकदा सांगा.",
                "en": "Sorry, I didn't catch that. Please say it once more."},
    "silence": {"hi": "कोई जल्दी नहीं। जब तैयार हों, बोलिए। या नीचे चित्र छूकर बताइए।",
                "mr": "घाई नाही. तयार असाल तेव्हा बोला. किंवा खालची चित्रं दाबून सांगा.",
                "en": "No hurry. Speak when you are ready, or tap the pictures below."},
    "only_yes": {"hi": "अच्छा। अब अपने शब्दों में बताइए, कब लेनी है?", "mr": "बरं. आता तुमच्या शब्दांत सांगा, कधी घ्यायचे?",
                 "en": "Good. Now say it in your own words: when do you take it?"},
    "simpler": {"hi": "आसान शब्दों में सुनिए।", "mr": "सोप्या शब्दांत ऐका.", "en": "Here it is, more simply."},
    "number_check": {"hi": "आपने कहा {n} दिन, सही है?", "mr": "तुम्ही {n} दिवस म्हणालात, बरोबर?",
                     "en": "You said {n} days, is that right?"},
    "emergency": {"hi": "यह इमरजेंसी हो सकती है। अभी 108 पर कॉल कीजिए।",
                  "mr": "ही आणीबाणी असू शकते. आत्ताच 108 वर फोन करा.",
                  "en": "This may be an emergency. Call 108 now."},
    "clinical": {"hi": "यह सवाल डॉक्टर या केमिस्ट से पूछिए। हम सिर्फ़ पर्ची पढ़कर सुनाते हैं।",
                 "mr": "हा प्रश्न डॉक्टर किंवा केमिस्टला विचारा. आम्ही फक्त चिठ्ठी वाचून सांगतो.",
                 "en": "Please ask the doctor or chemist this. We only read out the prescription."},
    "not_in_plan": {"hi": "{name} आपकी पर्ची में नहीं है। डॉक्टर या केमिस्ट से पूछिए।",
                    "mr": "{name} तुमच्या चिठ्ठीत नाही. डॉक्टर किंवा केमिस्टला विचारा.",
                    "en": "{name} is not on your prescription. Please ask the doctor or chemist."},
    "next": {"hi": "अगली दवा।", "mr": "पुढचे औषध.", "en": "Next medicine."},
    "move_on": {"hi": "कोई बात नहीं। केमिस्ट आपको यह दवा एक बार फिर समझा देंगे।",
                "mr": "काही हरकत नाही. केमिस्ट तुम्हाला हे औषध पुन्हा एकदा समजावून सांगतील.",
                "en": "That's fine. The chemist will go over this medicine with you once more."},
    "done": {"hi": "सब दवाइयाँ हो गईं। अपनी पर्ची साथ रखिए।", "mr": "सगळी औषधे झाली. तुमची चिठ्ठी जवळ ठेवा.",
             "en": "That's all your medicines. Keep your slip with you."},
}


class CardRow(BaseModel):
    key: Literal["purpose", "when", "amount", "food", "days", "lasa", "missing"]
    text: str


class Card(BaseModel):
    number: int
    name: str
    slots: list[str] = Field(default_factory=list)
    food: str | None = None
    days: int | None = None
    ongoing: bool = False
    as_needed: bool = False
    rows: list[CardRow]
    speech: str
    simple: str
    ask: str
    lasa: list[str] = Field(default_factory=list)


def _join(words: list[str], lang: str) -> str:
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + f" {_AND[lang]} " + words[-1]


def _amount_text(line: RxLine, lang: str) -> str | None:
    if line.amount is None or not line.amount_unit:
        return None
    one, many = _UNIT[lang].get(line.amount_unit, _UNIT[lang]["tablet"])
    unit = one if line.amount <= 1 else many
    if lang == "en" and line.amount == 0.5:
        return f"half a {one}"
    return f"{num(line.amount, lang)} {unit}"


def _stop(lang: str) -> str:
    return "." if lang != "hi" else "।"


def render_card(line: RxLine, number: int, lang: PatientLang) -> Card:
    """One medicine as fixed sentences in the patient's language."""
    p = _stop(lang)
    rows: list[CardRow] = []
    name = line.name
    if line.purpose and line.purpose in PURPOSE:
        rows.append(CardRow(key="purpose", text={"hi": f"यह {PURPOSE[line.purpose]['hi']} है",
                                                 "mr": f"हे {PURPOSE[line.purpose]['mr']} आहे",
                                                 "en": f"This is {PURPOSE[line.purpose]['en']}"}[lang] + p))
    slot_words = [SLOT_WORDS[lang][s] for s in line.slots]
    if line.as_needed:
        cond = _CONDITION[lang][line.condition or "needed"]
        when = {"hi": f"कब: {cond}", "mr": f"कधी: {cond}", "en": f"When: {cond}"}[lang] + p
        if line.max_per_day:
            n = num(line.max_per_day, lang)
            when += " " + {"hi": f"दिन में {n} बार से ज़्यादा नहीं", "mr": f"दिवसातून {n} वेळांपेक्षा जास्त नाही",
                           "en": f"Not more than {n} times a day"}[lang] + p
        rows.append(CardRow(key="when", text=when))
    elif slot_words:
        n = num(len(slot_words), lang)
        rows.append(CardRow(key="when", text={"hi": f"कब: {_join(slot_words, lang)}, यानी दिन में {n} बार",
                                              "mr": f"कधी: {_join(slot_words, lang)}, म्हणजे दिवसातून {n} वेळा",
                                              "en": f"When: {_join(slot_words, lang)}, so {n} times a day"}[lang] + p))
    amount = _amount_text(line, lang)
    if amount:
        rows.append(CardRow(key="amount", text={"hi": f"हर बार: {amount}", "mr": f"प्रत्येक वेळी: {amount}",
                                                "en": f"Each time: {amount}"}[lang] + p))
    if line.food:
        food = FOOD_WORDS[lang][line.food]
        rows.append(CardRow(key="food", text=(food[0].upper() + food[1:] if lang == "en" else food) + p))
    if line.days and not line.as_needed:
        n = num(line.days, lang)
        rows.append(CardRow(key="days", text={"hi": f"कितने दिन: {n} दिन तक", "mr": f"किती दिवस: {n} दिवस",
                                              "en": f"For {n} days"}[lang] + p))
    elif line.ongoing:
        rows.append(CardRow(key="days", text={"hi": "रोज़, जब तक डॉक्टर न कहें", "mr": "रोज, डॉक्टर सांगतील तोपर्यंत",
                                              "en": "Every day, until your doctor says otherwise"}[lang] + p))
    elif not line.as_needed:
        rows.append(CardRow(key="missing", text={"hi": "कितने दिन: पर्ची पर नहीं लिखा। केमिस्ट से पूछिए",
                                                 "mr": "किती दिवस: चिठ्ठीवर लिहिलेले नाही. केमिस्टला विचारा",
                                                 "en": "How many days: not written. Please ask the chemist"}[lang] + p))
    for other in line.lasa:
        rows.append(CardRow(key="lasa", text={
            "hi": f"ध्यान दें: {name} और {other} के नाम मिलते-जुलते हैं। पत्ते पर {name} लिखा है, यह देख लीजिए",
            "mr": f"लक्ष द्या: {name} आणि {other} ही नावे सारखी वाटतात. पाकिटावर {name} लिहिले आहे का ते पाहा",
            "en": f"Careful: {name} and {other} sound alike. Check that the strip says {name}"}[lang] + p))
    head = {"hi": f"दवा नंबर {num(number, 'hi')}: {name}", "mr": f"औषध क्रमांक {num(number, 'mr')}: {name}",
            "en": f"Medicine number {number}: {name}"}[lang] + p
    speech = " ".join([head] + [r.text for r in rows])
    simple_bits = [name] + ([_CONDITION[lang][line.condition or "needed"]] if line.as_needed else slot_words)
    if amount:
        simple_bits.append(amount)
    if line.food:
        simple_bits.append(FOOD_WORDS[lang][line.food])
    if line.days and not line.as_needed:
        simple_bits.append({"hi": f"{num(line.days, 'hi')} दिन", "mr": f"{num(line.days, 'mr')} दिवस",
                            "en": f"{num(line.days, 'en')} days"}[lang])
    if lang == "en":
        simple_bits = [b[0].upper() + b[1:] for b in simple_bits]
    simple = f"{p} ".join(simple_bits) + p
    return Card(number=number, name=name, slots=list(line.slots), food=line.food, days=line.days, ongoing=line.ongoing,
                as_needed=line.as_needed, rows=rows, speech=speech, simple=simple,
                ask=PHRASES["ask"][lang].format(name=name), lasa=list(line.lasa))


_HING_SLOT = {"morning": "subah", "afternoon": "dopahar", "evening": "shaam", "night": "raat", "bedtime": "sone se pehle"}
_HING_FOOD = {"after": "khane ke baad", "before": "khane se pehle", "empty": "khali pet"}
_EN_SLOT = {"morning": "morning", "afternoon": "afternoon", "evening": "evening", "night": "night", "bedtime": "bedtime"}


def chemist_readback(lines: list[RxLine], lang: str = "hi") -> str:
    """What the chemist hears before saying haan: every line, in counter Hinglish or English."""
    parts: list[str] = []
    for i, line in enumerate(lines, 1):
        bits = [f"{i}. {line.name}"]
        if line.as_needed:
            bits.append("zarurat pe" if lang == "hi" else "only when needed")
            if line.max_per_day:
                bits.append(f"din mein {line.max_per_day} baar tak" if lang == "hi" else f"up to {line.max_per_day} a day")
        else:
            bits.append(" ".join((_HING_SLOT if lang == "hi" else _EN_SLOT)[s] for s in line.slots))
        if line.amount is not None and line.amount_unit:
            amt = f"{line.amount:g} {line.amount_unit}"
            bits.append(amt + (" (assumed)" if line.amount_assumed and lang == "en" else " (maana)" if line.amount_assumed else ""))
        if line.food:
            bits.append(_HING_FOOD[line.food] if lang == "hi" else FOOD_WORDS["en"][line.food])
        if line.days and not line.as_needed:
            bits.append(f"{line.days} din" if lang == "hi" else f"{line.days} days")
        elif line.ongoing:
            bits.append("roz" if lang == "hi" else "every day")
        parts.append(", ".join(b for b in bits if b))
    tail = " Sahi hai? Haan boliye." if lang == "hi" else " Is that right? Say yes."
    return ". ".join(parts) + "." + tail


def phrases(lang: PatientLang) -> dict[str, str]:
    return {k: v[lang] for k, v in PHRASES.items()}
