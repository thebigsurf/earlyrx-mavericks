"""The public face of the health signal: plain-language advisories for a pin code.

Nothing here is public until a health officer has confirmed the alert (ASHA reports took it to "confirmed")
and pressed "Publish to the public". Advice is fixed templates per illness group in Hindi, Marathi and
English, never generated text, and never names a medicine to buy. When no alert has been published yet,
one sample advisory is shown for the demo, clearly labelled as sample data.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from .errors import Conflict
from .models import Alert
from .store import utc_now

router = APIRouter(prefix="/api", tags=["public"])

LANGS = ("hi", "mr", "en")
HELPLINES = [
    {"number": "104", "label": {"en": "Health advice helpline", "hi": "स्वास्थ्य सलाह हेल्पलाइन",
                                 "mr": "आरोग्य सल्ला हेल्पलाइन"}},
    {"number": "108", "label": {"en": "Ambulance", "hi": "एम्बुलेंस", "mr": "रुग्णवाहिका"}},
]
HEALTH_CENTRE = {
    "en": "your nearest government health centre",
    "hi": "आपका सबसे नज़दीकी सरकारी स्वास्थ्य केंद्र",
    "mr": "तुमचे जवळचे सरकारी आरोग्य केंद्र",
}
SAMPLE_PIN = "400022"
SAMPLE_NOTE = {
    "en": "Sample data for the demo. Not a real health advisory.",
    "hi": "डेमो के लिए नमूना डेटा। यह असली स्वास्थ्य सूचना नहीं है।",
    "mr": "डेमोसाठी नमुना माहिती. ही खरी आरोग्य सूचना नाही.",
}

# Fixed advice per illness group. Plain words, no medicine brands, nothing to buy.
TEMPLATES: dict[str, dict[str, Any]] = {
    "diarrhoea": {
        "illness": {"en": "loose motions / diarrhoea", "hi": "दस्त / पतले दस्त", "mr": "जुलाब / अतिसार"},
        "advice": {
            "en": ["Drink only boiled or chlorinated water.",
                   "Give ORS after each loose motion.",
                   "Children with loose motions need zinc from the health centre for 14 days.",
                   "Wash hands with soap before eating and after the toilet.",
                   "Go to the health centre at once if there is blood in the stool or a child is very sleepy."],
            "hi": ["सिर्फ़ उबला हुआ या क्लोरीन मिला पानी पिएँ।",
                   "हर पतले दस्त के बाद ओआरएस का घोल दें।",
                   "दस्त वाले बच्चों को स्वास्थ्य केंद्र से 14 दिन ज़िंक दिलवाएँ।",
                   "खाने से पहले और शौच के बाद साबुन से हाथ धोएँ।",
                   "मल में खून हो या बच्चा बहुत सुस्त हो तो तुरंत स्वास्थ्य केंद्र जाएँ।"],
            "mr": ["फक्त उकळलेले किंवा क्लोरीन घातलेले पाणी प्या.",
                   "प्रत्येक जुलाबानंतर ओआरएस द्या.",
                   "जुलाब झालेल्या मुलांना आरोग्य केंद्रातून 14 दिवस झिंक द्या.",
                   "जेवणापूर्वी आणि शौचानंतर साबणाने हात धुवा.",
                   "शौचात रक्त असेल किंवा मूल खूप सुस्त असेल तर लगेच आरोग्य केंद्रात जा."],
        },
    },
    "fever": {
        "illness": {"en": "fever", "hi": "बुखार", "mr": "ताप"},
        "advice": {
            "en": ["Empty any standing water around your home: pots, tyres, coolers.",
                   "Sleep under a mosquito net and cover arms and legs.",
                   "Drink plenty of fluids and rest.",
                   "See a doctor if the fever lasts more than 2 days.",
                   "Do not take medicines on your own; ask the health centre."],
            "hi": ["घर के आसपास जमा पानी हटाएँ: बर्तन, टायर, कूलर।",
                   "मच्छरदानी में सोएँ और हाथ-पैर ढक कर रखें।",
                   "खूब पानी पिएँ और आराम करें।",
                   "बुखार 2 दिन से ज़्यादा रहे तो डॉक्टर को दिखाएँ।",
                   "अपने आप दवा न लें, स्वास्थ्य केंद्र से पूछें।"],
            "mr": ["घराजवळ साचलेले पाणी काढून टाका: भांडी, टायर, कूलर.",
                   "मच्छरदाणीत झोपा आणि हात-पाय झाकून ठेवा.",
                   "भरपूर पाणी प्या आणि विश्रांती घ्या.",
                   "ताप 2 दिवसांपेक्षा जास्त राहिला तर डॉक्टरांना दाखवा.",
                   "स्वतःहून औषध घेऊ नका, आरोग्य केंद्रात विचारा."],
        },
    },
    "respiratory": {
        "illness": {"en": "cough, cold and breathing trouble", "hi": "खाँसी, सर्दी और साँस की तकलीफ़",
                    "mr": "खोकला, सर्दी आणि श्वासाचा त्रास"},
        "advice": {
            "en": ["Cover your mouth when you cough or sneeze.",
                   "Keep rooms airy and avoid smoke.",
                   "See a doctor if breathing is fast or difficult, or a child cannot drink."],
            "hi": ["खाँसते या छींकते समय मुँह ढकें।",
                   "कमरे हवादार रखें और धुएँ से बचें।",
                   "साँस तेज़ या मुश्किल हो, या बच्चा पी न पाए तो डॉक्टर को दिखाएँ।"],
            "mr": ["खोकताना किंवा शिंकताना तोंड झाका.",
                   "खोल्या हवेशीर ठेवा आणि धुरापासून दूर राहा.",
                   "श्वास जलद किंवा अवघड असेल, किंवा मूल पिऊ शकत नसेल तर डॉक्टरांना दाखवा."],
        },
    },
}
GENERIC: dict[str, Any] = {
    "illness": {"en": "an illness", "hi": "एक बीमारी", "mr": "एक आजार"},
    "advice": {
        "en": ["Drink safe water and wash hands with soap.", "See a doctor if you feel unwell for more than 2 days."],
        "hi": ["साफ़ पानी पिएँ और साबुन से हाथ धोएँ।", "2 दिन से ज़्यादा तबीयत ख़राब रहे तो डॉक्टर को दिखाएँ।"],
        "mr": ["सुरक्षित पाणी प्या आणि साबणाने हात धुवा.", "2 दिवसांपेक्षा जास्त बरे वाटत नसेल तर डॉक्टरांना दाखवा."],
    },
}
HEADLINE = {
    "en": "More cases of {illness} than usual in {area} since {since}.",
    "hi": "{area} में {since} से {illness} के मामले सामान्य से ज़्यादा हैं।",
    "mr": "{area} मध्ये {since} पासून {illness} चे रुग्ण नेहमीपेक्षा जास्त आहेत.",
}
GO_TO = {
    "en": "If unsure, go to {centre}. Call 104 for advice, 108 for an ambulance.",
    "hi": "शक हो तो {centre} जाएँ। सलाह के लिए 104, एम्बुलेंस के लिए 108 पर फ़ोन करें।",
    "mr": "शंका असल्यास {centre} येथे जा. सल्ल्यासाठी 104, रुग्णवाहिकेसाठी 108 वर फोन करा.",
}
MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर",
           "दिसंबर"],
    "mr": ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर",
           "नोव्हेंबर", "डिसेंबर"],
}


def template(group: str) -> dict[str, Any]:
    return TEMPLATES.get(group, GENERIC)


def plain_date(iso: str, lang: str) -> str:
    try:
        _, m, d = (int(x) for x in iso[:10].split("-"))
        return f"{d} {MONTHS[lang][m - 1]}"
    except (ValueError, IndexError):
        return iso


class PublicAlert(BaseModel):
    key: str  # opaque handle for list keys and publishing; never shown in the UI
    area: str
    areas: list[str]
    pins: list[str]
    group: str
    illness: dict[str, str]
    since: str
    since_text: dict[str, str]
    headline: dict[str, str]
    advice: dict[str, list[str]]
    health_centre: dict[str, str]
    go_to: dict[str, str]
    helplines: list[dict[str, Any]]
    share_text: dict[str, str]
    sample: bool = False
    sample_note: dict[str, str] = Field(default_factory=dict)
    published: bool = False
    published_at: str = ""


class PublishRequest(BaseModel):
    published_by: str = Field(default="Health officer", min_length=1, max_length=80)


def build_public(alert: Alert, ref: Any, *, sample: bool = False, published_at: str = "") -> PublicAlert:
    t = template(alert.group)
    areas = [ref.area(p) for p in alert.pins]
    area = areas[0] if areas else ""
    since_text = {lang: plain_date(alert.started, lang) for lang in LANGS}
    headline = {lang: HEADLINE[lang].format(illness=t["illness"][lang], area=area, since=since_text[lang])
                for lang in LANGS}
    go_to = {lang: GO_TO[lang].format(centre=HEALTH_CENTRE[lang]) for lang in LANGS}
    share: dict[str, str] = {}
    for lang in LANGS:
        lines = [headline[lang], *[f"- {a}" for a in t["advice"][lang]], go_to[lang]]
        if sample:
            lines.append(SAMPLE_NOTE[lang])
        share[lang] = "\n".join(lines)
    return PublicAlert(
        key=alert.alert_id, area=area, areas=areas, pins=list(alert.pins), group=alert.group,
        illness=dict(t["illness"]), since=alert.started[:10], since_text=since_text, headline=headline,
        advice={k: list(v) for k, v in t["advice"].items()}, health_centre=dict(HEALTH_CENTRE), go_to=go_to,
        helplines=HELPLINES, share_text=share, sample=sample, sample_note=dict(SAMPLE_NOTE) if sample else {},
        published=bool(published_at), published_at=published_at,
    )


def _published(store: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for rec in store._list("public_advisories"):
        out.setdefault(str(rec.get("alert_id", "")), str(rec.get("created_at", "")))
    return out


def public_alerts(c: Any, pin: str | None = None, *, include_sample: bool = True) -> list[PublicAlert]:
    """Only alerts that are confirmed AND published by an officer; a labelled sample when none is published."""
    published = _published(c.store)
    alerts = c.signal.alerts()
    out = [build_public(a, c.ref, published_at=published[a.alert_id])
           for a in alerts if a.alert_id in published and a.status == "confirmed"]
    if not out and include_sample:
        sample = next((a for a in alerts if SAMPLE_PIN in a.pins), None)
        if sample is not None:
            out.append(build_public(sample, c.ref, sample=True))
    if pin:
        out = [p for p in out if pin in p.pins]
    return out


def publish(c: Any, alert_id: str, by: str) -> PublicAlert:
    alert = c.signal.alert(alert_id)  # 404 when unknown
    if alert.status != "confirmed":
        raise Conflict("Only a confirmed alert can be published. It needs ASHA reports from the ground first.")
    when = _published(c.store).get(alert_id)
    if not when:
        when = utc_now()
        c.store._append("public_advisories", {"alert_id": alert_id, "published_by": by, "created_at": when})
        c.store.add_audit(by, "public_advisory_published", alert_id, f"Published the public advisory for {alert_id}.")
    return build_public(alert, c.ref, published_at=when)


@router.get("/public/alerts", response_model=list[PublicAlert])
def get_public_alerts(request: Request,
                      pin: str | None = Query(default=None, pattern=r"^\d{6}$")) -> list[PublicAlert]:
    return public_alerts(request.app.state.ctx, pin)


@router.get("/officer/alerts/{alert_id}/public-preview", response_model=PublicAlert)
def preview(request: Request, alert_id: str) -> PublicAlert:
    c = request.app.state.ctx
    return build_public(c.signal.alert(alert_id), c.ref, published_at=_published(c.store).get(alert_id, ""))


@router.post("/officer/alerts/{alert_id}/publish", response_model=PublicAlert)
def post_publish(request: Request, alert_id: str, body: PublishRequest | None = None) -> PublicAlert:
    return publish(request.app.state.ctx, alert_id, (body or PublishRequest()).published_by)
