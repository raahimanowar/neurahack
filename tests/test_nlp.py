"""A-05: NLP utilities (ARCHITECTURE.md §5.2, §6.2 REPORT_TEXT_NORM; TASKS.md A-05)."""

from __future__ import annotations

import csv
import os
from pathlib import Path

import pytest

from app.nlp.banglish import detect_language
from app.nlp.gazetteer import Gazetteer
from app.nlp.normalize import normalize_text

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("DATA_PACK_DIR", ROOT / "Data_Pack" / "Data_Pack"))


def _reports() -> dict[str, dict]:
    rows = {}
    for f in ("samples/citizen_reports.csv", "scenarios/scenario_b_report_flood/citizen_reports_burst.csv"):
        with open(DATA / f, encoding="utf-8", newline="") as fh:
            rows.update({r["report_id"]: r for r in csv.DictReader(fh)})
    return rows


@pytest.fixture(scope="module")
def gaz() -> Gazetteer:
    return Gazetteer.from_csv(DATA / "samples" / "landmark_gazetteer.csv")


@pytest.fixture(scope="module")
def reports() -> dict[str, dict]:
    return _reports()


# ------------------------------------------------------------------ normalize
def test_nlp_normalize_chandrabindu_and_nfc():
    assert normalize_text("বেড়িবাধ") == normalize_text("বেড়িবাঁধ")
    # precomposed ড় (U+09DC) vs decomposed ড + ় (U+09A1 U+09BC)
    assert normalize_text("বেড়ি") == normalize_text("বেড়ি")


def test_nlp_normalize_punctuation_case_digits():
    assert normalize_text("Mirpur-10,  LOW pressure!") == "mirpur 10 low pressure"
    assert normalize_text("ধানমন্ডি ২৭-এ পানি নেই") == "ধানমন্ডি ২৭ এ পানি নেই"
    assert normalize_text("ধানমন্ডি ২৭", ascii_digits=True) == "ধানমন্ডি 27"
    assert normalize_text(None) == ""


# ------------------------------------------------------------------ language
@pytest.mark.parametrize("rid,expected", [
    ("RPT-1010", "bn_latn"),   # "Mirpur 10 e shower e pani kom", labelled en
    ("RPT-1020", "bn_latn"),   # "Dhanmondi road e matro trickle", labelled en
    ("RPT-1003", "bn"),        # pure Bangla, labelled mixed
    ("RPT-1001", "bn"),
    ("RPT-1002", "en"),        # "Low pressure near Beribadh WASA line"
    ("RPT-B-0005", "en"),      # "WASA line dry Dhanmondi 27"
    ("RPT-B-0009", "en"),      # "help dhanmondi water"
])
def test_nlp_language_detection_on_pack(reports, rid, expected):
    assert detect_language(reports[rid]["text"]) == expected


def test_nlp_language_mixed_and_empty():
    assert detect_language("ধানমন্ডি ২৭ এ water pressure low") == "mixed"
    assert detect_language("") == "en"


# ------------------------------------------------------------------ gazetteer
def test_nlp_gazetteer_spelling_variants_same_dma(gaz):
    a = gaz.locate(text="মোহাম্মদপুর বেড়িবাধে পানির চাপ খুব কম")
    b = gaz.locate(text="বেড়িবাঁধে পানি আসে না")
    assert a.dma_id == b.dma_id == "DMA-GUL-014"
    assert a.source == b.source == "text" and not a.needs_review


@pytest.mark.parametrize("rid", ["RPT-B-0005", "RPT-B-0007", "RPT-B-0009"])
def test_nlp_reports_without_hint_map_to_dhn(gaz, reports, rid):
    r = reports[rid]
    assert not r["dma_id_hint"]
    m = gaz.locate(text=r["text"], landmark=r["landmark"], dma_id_hint=r["dma_id_hint"])
    print(f"{rid}: {r['text']!r} -> {m.dma_id} via {m.source} ({m.matched})")
    assert m.dma_id == "DMA-DHN-003" and not m.needs_review


def test_nlp_text_only_mapping_without_landmark(gaz):
    m = gaz.locate(text="low pressure dhanmondi")
    assert (m.dma_id, m.source) == ("DMA-DHN-003", "text")


@pytest.mark.parametrize("text", ["Mirpur e pani nai", "low pressure in mirpur", "মিরপুরে পানি নেই"])
def test_nlp_bare_mirpur_is_flagged_not_guessed(gaz, text):
    m = gaz.locate(text=text)
    assert m.dma_id is None and m.needs_review
    assert set(m.candidates) == {"DMA-MDP-007", "DMA-MDP-019"}


@pytest.mark.parametrize("text,dma", [
    ("Mirpur 10 e shower e pani kom", "DMA-MDP-007"),
    ("mirpur-12 pallabi low pressure", "DMA-MDP-019"),
    ("মিরপুর ১০ এ পানি নেই", "DMA-MDP-007"),
])
def test_nlp_full_mirpur_alias_resolves(gaz, text, dma):
    assert gaz.locate(text=text).dma_id == dma


def test_nlp_hint_wins_and_disagreement_is_flagged(gaz):
    assert gaz.locate(text="x", landmark="Beribadh", dma_id_hint="DMA-GUL-014").dma_id == "DMA-GUL-014"
    m = gaz.locate(text="x", landmark="Dhanmondi 27", dma_id_hint="DMA-GUL-014")
    assert m.dma_id == "DMA-GUL-014" and m.needs_review


def test_nlp_unknown_place_is_flagged(gaz):
    m = gaz.locate(text="no water since morning", landmark="Some Market")
    assert m.dma_id is None and m.needs_review and m.source == "none"


def test_nlp_every_pack_report_with_landmark_resolves(gaz, reports):
    """All 15 pack reports name a known landmark; none should need review."""
    for rid, r in reports.items():
        m = gaz.locate(text=r["text"], landmark=r["landmark"], dma_id_hint=r["dma_id_hint"])
        assert m.dma_id and not m.needs_review, (rid, m)
