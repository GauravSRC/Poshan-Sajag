import json
from pathlib import Path

import pandas as pd
import pytest

from poshan.linkage.normalize import normalize_record, parse_awc, parse_dob, parse_sex
from poshan.linkage.phonetic_hi import hindi_phonetic_key, split_name, to_ascii_name
from poshan.linkage.review import apply_decision, build_cards, question_hi
from poshan.linkage.serve import classify

ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts"


def test_aarav_variants_collide_across_scripts() -> None:
    keys = {hindi_phonetic_key(n) for n in ("Aarav", "Arav", "आरव", "AARAV", "Aarav Kumar")}
    assert keys == {"arav"}


def test_priya_and_pooja_do_not_collide() -> None:
    assert hindi_phonetic_key("Priya") == hindi_phonetic_key("प्रिया")
    assert hindi_phonetic_key("Priya") != hindi_phonetic_key("Pooja")
    assert hindi_phonetic_key("Pooja") == hindi_phonetic_key("पूजा") == hindi_phonetic_key("Puja")


@pytest.mark.parametrize("group", [
    ("Lakshmi", "Laxmi", "लक्ष्मी"),
    ("Krishna", "कृष्णा"),
    ("Mahesh", "महेश", "Mahes"),
    ("Kabir", "कबीर", "Kabeer"),
    ("Vaishnavi", "Waishnavi", "वैष्णवी"),
    ("Chandni", "चाँदनी"),
    ("Anjali", "अंजलि"),
    ("Deepak", "दीपक", "Dipak"),
])
def test_common_spelling_variants_share_a_key(group) -> None:
    assert len({hindi_phonetic_key(n) for n in group}) == 1


@pytest.mark.parametrize("a,b", [("Rohan", "Mohan"), ("Sana", "Sonam"), ("Amit", "Ankit"), ("Neha", "Nisha")])
def test_distinct_names_stay_distinct(a, b) -> None:
    assert hindi_phonetic_key(a) != hindi_phonetic_key(b)


def test_honorifics_and_baby_of_are_split_out() -> None:
    assert split_name("Aarav Kumar") == {"given": "aarav", "surname": None, "honorific": "kumar", "baby_of": None}
    assert split_name("Rekha Devi Yadav")["surname"] == "yadav"
    assert split_name("Baby of Shabana")["baby_of"] == "shabana"
    assert to_ascii_name("आरव") == "arava"


def test_dob_sex_awc_parsing() -> None:
    assert parse_dob("2025-11-05") == ("2025-11-05", 2025)
    assert parse_dob("05/11/2025") == ("2025-11-05", 2025)
    assert parse_dob("05-11-2025") == ("2025-11-05", 2025)
    assert parse_dob("2025") == (None, 2025)
    assert parse_dob("13-25-2025") == (None, 2025)  # impossible date keeps the year only
    assert parse_dob(None) == (None, None)
    assert parse_sex("पुरुष") == "M" and parse_sex("Female") == "F" and parse_sex("x") is None
    assert parse_awc("VNS/SJP/AWC07") == "07"
    assert parse_awc("AWC 7") == "07"
    assert parse_awc(None, "Neemtola", {"neemtola": "09"}) == "09"


def test_normalize_record_fields() -> None:
    rec = {"src_id": "EKV-1", "source": "ekavach", "given_raw": "आरव", "father_raw": "महेश", "mother_raw": None,
           "dob_raw": "05-11-2025", "sex_raw": "पुरुष", "awc_raw": "VNS/SJP/AWC07", "village_raw": None, "phone_hash": None}
    n = normalize_record(rec, {})
    assert n["given_phon"] == "arav" and n["father_phon"] == "mahes" and n["awc"] == "07" and n["sex"] == "M"
    assert n["dob"] == "2025-11-05"


def test_thresholds() -> None:
    assert classify(0.97) == "auto_link"
    assert classify(0.8) == "review"
    assert classify(0.3) == "separate"


def test_linkage_metrics_on_fixture() -> None:
    from poshan.linkage.train_splink import evaluate

    truth = pd.Series({"a1": "A", "a2": "A", "a3": "A", "b1": "B", "b2": "B", "c1": "C"})
    pred = pd.DataFrame({
        "unique_id_l": ["a1", "a1", "b1", "a3"],
        "unique_id_r": ["a2", "a3", "b2", "c1"],
        "match_probability": [0.99, 0.97, 0.96, 0.7],
    })
    clusters = {"a1": "1", "a2": "1", "a3": "1", "b1": "2", "b2": "2", "c1": "3"}
    m = evaluate(pred, clusters, truth)
    # true pairs: a1-a2, a1-a3, a2-a3, b1-b2 (4). Direct links >= 0.95: 3, all correct.
    assert m["pairwise_at_auto_link"]["precision"] == 1.0
    assert m["pairwise_at_auto_link"]["recall"] == 0.75
    assert m["clustered_pairs"]["f1"] == 1.0
    assert m["cluster_purity"] == 1.0


@pytest.mark.skipif(not (ARTIFACTS / "evidence" / "linkage.json").exists(), reason="linkage not built")
def test_committed_linkage_meets_precision_target() -> None:
    ev = json.loads((ARTIFACTS / "evidence" / "linkage.json").read_text())
    assert ev["synthetic"] is True
    assert ev["pairwise_at_auto_link"]["precision"] >= 0.97
    assert ev["clustered_pairs"]["f1"] >= 0.95


def _pair(l_gold, r_gold, r_src, p=0.9):
    side = {"source": "pt", "given_norm": "x", "mother_norm": "y", "father_norm": None, "dob": "2024-01-01",
            "dob_year": 2024, "sex": "M", "awc": "07"}
    return {"left": {"src_id": "L", "golden_id": l_gold, **side}, "right": {"src_id": r_src, "golden_id": r_gold, **side},
            "match_probability": p, "gamma": {"given_name": 3, "dob": 0, "household": 4, "sex": 1, "awc": 1}}


def test_review_cards_dedupe_and_merge() -> None:
    pairs = [_pair("PS-07-0052", "PS-07-0053", "PT-2", 0.92), _pair("PS-07-0053", "PS-07-0052", "UWN-9", 0.91),
             _pair("PS-07-0001", None, "EKV-5", 0.7)]
    cards = build_cards(pairs)
    assert len(cards) == 2
    assert cards[0].agreements["dob"] == "differs" and cards[0].agreements["household"] == "same"
    mapping = {"PT-1": "PS-07-0052", "PT-2": "PS-07-0053", "UWN-9": "PS-07-0053", "EKV-5": None}
    res = apply_decision(cards[0], "same", mapping)
    assert res.merged and set(mapping.values()) == {cards[0].left_child, None}
    res2 = apply_decision(cards[1], "different", mapping)
    assert not res2.merged and mapping["EKV-5"] is None
    assert question_hi("child") == "क्या यह वही बच्चा है?"
