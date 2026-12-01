"""Public advisories: only confirmed + published alerts, fixed templates per language, publish needs confirmed."""

from __future__ import annotations

import re

import pytest

from app import public_alerts as pa
from tests.conftest import needs_real_data

MEDICINE_WORDS = re.compile(r"paracetamol|crocin|dolo|antibiotic|metronidazole|norflox|ciprofloxacin|azithro",
                            re.I)


def _confirm(ctx, alert_id):
    """Pretend ASHA reports took this alert to confirmed (the demo flow) without changing other alerts."""
    real = ctx.signal.alerts

    def patched():
        out = []
        for a in real():
            out.append(a.model_copy(update={"status": "confirmed"}) if a.alert_id == alert_id else a)
        return out

    ctx.signal.alerts = patched  # type: ignore[method-assign]

    def one(aid):
        for a in patched():
            if a.alert_id == aid:
                return a
        raise pa.Conflict("missing")
    ctx.signal.alert = one  # type: ignore[method-assign]


@pytest.mark.parametrize("group", ["diarrhoea", "fever", "respiratory", "unknown"])
def test_templates_have_all_three_languages(group):
    t = pa.template(group)
    for lang in pa.LANGS:
        assert t["illness"][lang]
        assert len(t["advice"][lang]) >= 2


def test_templates_same_length_per_language():
    for t in [*pa.TEMPLATES.values(), pa.GENERIC]:
        assert len({len(t["advice"][lang]) for lang in pa.LANGS}) == 1


def test_templates_never_name_medicines_to_buy():
    for t in [*pa.TEMPLATES.values(), pa.GENERIC]:
        for lang in pa.LANGS:
            assert not any(MEDICINE_WORDS.search(line) for line in t["advice"][lang])


def test_diarrhoea_advice_covers_water_ors_zinc_danger_signs():
    en = " ".join(pa.TEMPLATES["diarrhoea"]["advice"]["en"]).lower()
    for word in ("boiled", "chlorinated", "ors", "zinc", "blood", "sleepy"):
        assert word in en


def test_fever_advice_covers_water_nets_two_days():
    en = " ".join(pa.TEMPLATES["fever"]["advice"]["en"]).lower()
    for word in ("standing water", "net", "2 days"):
        assert word in en


def test_plain_date_in_each_language():
    assert pa.plain_date("2026-11-11", "en") == "11 November"
    assert pa.plain_date("2026-11-11", "hi") == "11 नवंबर"
    assert pa.plain_date("bad", "en") == "bad"


@needs_real_data
def test_nothing_public_without_confirm_and_publish(real_ctx):
    assert pa.public_alerts(real_ctx, include_sample=False) == []


@needs_real_data
def test_sample_shown_out_of_the_box_and_labelled(real_ctx):
    out = pa.public_alerts(real_ctx)
    assert len(out) == 1 and out[0].sample
    assert "400022" in out[0].pins
    assert "Sample" in out[0].sample_note["en"]
    assert "Sample" in out[0].share_text["en"]


@needs_real_data
def test_publish_requires_confirmed(real_ctx):
    alert = real_ctx.signal.alerts()[0]
    assert alert.status != "confirmed"
    with pytest.raises(pa.Conflict):
        pa.publish(real_ctx, alert.alert_id, "Officer")
    assert pa.public_alerts(real_ctx, include_sample=False) == []


@needs_real_data
def test_confirmed_but_unpublished_is_not_public(real_ctx):
    aid = real_ctx.signal.alerts()[0].alert_id
    _confirm(real_ctx, aid)
    assert pa.public_alerts(real_ctx, include_sample=False) == []


@needs_real_data
def test_published_confirmed_alert_is_public_and_replaces_sample(real_ctx):
    aid = next(a.alert_id for a in real_ctx.signal.alerts() if "400022" in a.pins)
    _confirm(real_ctx, aid)
    pub = pa.publish(real_ctx, aid, "Officer")
    assert pub.published and not pub.sample
    out = pa.public_alerts(real_ctx)
    assert [p.key for p in out] == [aid] and not out[0].sample
    assert pa.public_alerts(real_ctx, "400022")[0].area
    assert pa.public_alerts(real_ctx, "400050") == []
    # publishing twice keeps one record
    pa.publish(real_ctx, aid, "Officer")
    assert len(real_ctx.store._list("public_advisories")) == 1


@needs_real_data
def test_card_has_plain_words_helplines_and_centre(real_ctx):
    card = pa.public_alerts(real_ctx)[0]
    assert card.illness["en"] == "loose motions / diarrhoea"
    assert {h["number"] for h in card.helplines} == {"104", "108"}
    assert "government health centre" in card.go_to["en"]
    for lang in pa.LANGS:
        assert card.area in card.headline[lang]
        assert card.since_text[lang] in card.headline[lang]


@needs_real_data
def test_api_public_alerts_and_publish_conflict(client):
    r = client.get("/api/public/alerts", params={"pin": "400022"})
    assert r.status_code == 200 and r.json()[0]["sample"] is True
    assert client.get("/api/public/alerts", params={"pin": "40002"}).status_code in (400, 422)
    aid = r.json()[0]["key"]
    assert client.post(f"/api/officer/alerts/{aid}/publish", json={"published_by": "Dr Rao"}).status_code == 409
    prev = client.get(f"/api/officer/alerts/{aid}/public-preview")
    assert prev.status_code == 200 and prev.json()["published"] is False
    assert client.post("/api/officer/alerts/nope/publish").status_code == 404
