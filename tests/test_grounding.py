"""Family G — span grounding behavior, incl. known-limitation strict-xfails."""

import pytest

from medfence import Extraction, SourceDocument, Verdict, verify
from medfence.checks.grounding import check_grounding, frequency_in_grammar


def rx(payload, text, rp, **src_kw):
    return verify(Extraction("prescription", payload), SourceDocument(text, **src_kw), rp)


# ---------------- line-window localization ----------------


def test_strength_grounds_on_own_line_only(rp):
    src = "Rx\nTab Paracetamol 500 mg BD\nTab Amoxicillin 250 mg TDS"
    meds = [{"name": "Paracetamol", "strength": {"value": 250, "unit": "mg"}}]
    findings = check_grounding(SourceDocument(src), meds, rp)
    strength = [f for f in findings if f.field_path.endswith(".strength")]
    assert strength and all(f.verdict is not Verdict.PASS for f in strength)


def test_strength_window_cannot_borrow_next_line(rp):
    src = "Rx\nTab Paracetamol\nTab Amoxicillin 500 mg TDS"
    p = {
        "medications": [
            {
                "name": "Paracetamol",
                "strength": {"value": 500, "unit": "mg"},
                "frequency": "TDS",
                "form": "tab",
            }
        ]
    }
    assert rx(p, src, rp).overall is not Verdict.PASS


def test_unlocalized_strength_abstains_not_searches_whole_doc(rp):
    # Name doesn't ground -> no line anchor -> ABSTAIN, never whole-document search.
    src = "Rx\nTab Paracetamol 500 mg BD"
    meds = [{"name": "Qqqqq", "strength": {"value": 500, "unit": "mg"}}]
    findings = check_grounding(SourceDocument(src), meds, rp)
    strength = [f for f in findings if f.field_path.endswith(".strength")]
    assert [f.verdict for f in strength] == [Verdict.ABSTAIN]
    assert strength[0].evidence.rule_id == "cannot_localize"


# ---------------- orphan logic: FAIL vs ABSTAIN branches ----------------


def test_fabricated_med_is_orphan_fail(rp):
    src = "Rx\nTab Paracetamol 500 mg BD"
    meds = [{"name": "Zorvantrix", "strength": {"value": 100, "unit": "mg"}, "frequency": "BD"}]
    findings = check_grounding(SourceDocument(src), meds, rp)
    orphan = [f for f in findings if f.check_id == "grounding.no_orphans"]
    assert [f.verdict for f in orphan] == [Verdict.FAIL]


def test_undecidable_med_is_orphan_abstain(rp):
    # Low OCR: every grounding check ABSTAINs -> orphan must be ABSTAIN
    # (couldn't-check is not contradicted), still fail-closed.
    src = "Rx\nTab Paracetamol 500 mg BD"
    meds = [{"name": "Paracetamol", "strength": {"value": 500, "unit": "mg"}}]
    findings = check_grounding(SourceDocument(src, modality="ocr", ocr_confidence=0.1), meds, rp)
    orphan = [f for f in findings if f.check_id == "grounding.no_orphans"]
    assert [f.verdict for f in orphan] == [Verdict.ABSTAIN]
    assert orphan[0].evidence.rule_id == "undecidable"


def test_orphan_scan_not_confused_by_ten_plus_medications(rp):
    """$.medications[1] must not prefix-match $.medications[10]'s findings.
    med[1] has no name (undecidable -> orphan ABSTAIN); meds 10/11 ground fine.
    A prefix bug would pull their PASSes into med[1]'s scan and flip it to FAIL."""
    drugs = [
        "Paracetamol",
        "Cetirizine",
        "Amoxicillin",
        "Pantoprazole",
        "Metformin",
        "Glimepiride",
        "Telmisartan",
        "Amlodipine",
        "Atorvastatin",
        "Azithromycin",
        "Montelukast",
        "Domperidone",
    ]
    lines = ["Rx"] + [f"Tab {d} 10 mg BD" for d in drugs]
    src = "\n".join(lines)
    meds = [{"name": d, "strength": {"value": 10, "unit": "mg"}, "frequency": "BD"} for d in drugs]
    meds[1] = {"strength": {"value": 10, "unit": "mg"}, "frequency": "BD"}
    findings = check_grounding(SourceDocument(src), meds, rp)
    orphan = [
        f
        for f in findings
        if f.check_id == "grounding.no_orphans" and f.field_path == "$.medications[1]"
    ]
    assert [f.verdict for f in orphan] == [Verdict.ABSTAIN]
    assert orphan[0].evidence.rule_id == "undecidable"


# ---------------- gates and guards ----------------


def test_low_ocr_gates_name_and_strength(rp):
    src = "Rx\nTab Paracetamol 500 mg BD"
    meds = [{"name": "Paracetamol", "strength": {"value": 500, "unit": "mg"}}]
    findings = check_grounding(SourceDocument(src, modality="ocr", ocr_confidence=0.2), meds, rp)
    gated = [f for f in findings if f.evidence.rule_id == "ocr_confidence_floor"]
    assert {f.field_path.rsplit(".", 1)[-1] for f in gated} == {"name", "strength"}
    assert all(f.verdict is Verdict.ABSTAIN for f in gated)


def test_unknown_unit_fails(rp):
    src = "Rx\nTab Paracetamol 500 floz BD"
    meds = [{"name": "Paracetamol", "strength": {"value": 500, "unit": "floz"}}]
    findings = check_grounding(SourceDocument(src), meds, rp)
    assert any(
        f.check_id == "grounding.unit_integrity"
        and f.verdict is Verdict.FAIL
        and f.evidence.rule_id == "unknown_unit"
        for f in findings
    )


def test_unparseable_value_abstains(rp):
    src = "Rx\nTab Paracetamol 500 mg BD"
    meds = [{"name": "Paracetamol", "strength": {"value": "half", "unit": "mg"}}]
    findings = check_grounding(SourceDocument(src), meds, rp)
    strength = [f for f in findings if f.field_path.endswith(".strength")]
    assert [f.verdict for f in strength] == [Verdict.ABSTAIN]
    assert strength[0].evidence.rule_id == "unparseable_value"


def test_microgram_source_with_micro_sign_passes(rp):
    # µ (U+00B5) in the source, "mcg" in the extraction: same unit, must PASS.
    src = "Rx\nTab Thyronorm 50 µg OD"
    p = {
        "medications": [
            {
                "name": "Thyronorm",
                "strength": {"value": 50, "unit": "mcg"},
                "frequency": "OD",
                "form": "tab",
            }
        ]
    }
    assert rx(p, src, rp).overall is Verdict.PASS


# ---------------- frequency grammar ----------------


@pytest.mark.parametrize(
    "tok", ["OD", "bd", "TDS", "1-0-1", "1/2-0-1/2", "SOS", "once weekly", "empty stomach"]
)
def test_frequency_grammar_accepts(tok):
    assert frequency_in_grammar(tok)


@pytest.mark.parametrize("tok", ["ZID", "8-8-8", "QQ5X", "PRN9", "OD5", ""])
def test_frequency_grammar_rejects(tok):
    assert not frequency_in_grammar(tok)


# ---------------- known v0 limitations (strict xfail = executable docs) ----------------


@pytest.mark.xfail(
    strict=True,
    reason=(
        "known v0 limitation: name grounding anchors to the FIRST occurrence, so a "
        "legitimate prescription with the same drug at two strengths false-FAILs "
        "the second entry (friction, not false PASS)"
    ),
)
def test_duplicate_med_names_ground_independently(rp):
    src = "Rx\nTab Paracetamol 500 mg OD\nTab Paracetamol 650 mg HS"
    p = {
        "medications": [
            {
                "name": "Paracetamol",
                "strength": {"value": 500, "unit": "mg"},
                "frequency": "OD",
                "form": "tab",
            },
            {
                "name": "Paracetamol",
                "strength": {"value": 650, "unit": "mg"},
                "frequency": "HS",
                "form": "tab",
            },
        ]
    }
    assert rx(p, src, rp).overall is Verdict.PASS


@pytest.mark.xfail(
    strict=True,
    reason=(
        "known v0 limitation: frequency window matching keeps punctuation, so "
        "'TDS.' in the source vs extracted 'TDS' false-FAILs (friction, not false PASS)"
    ),
)
def test_trailing_punctuation_on_frequency_is_tolerated(rp):
    src = "Rx\nTab Paracetamol 500 mg TDS."
    p = {
        "medications": [
            {
                "name": "Paracetamol",
                "strength": {"value": 500, "unit": "mg"},
                "frequency": "TDS",
                "form": "tab",
            }
        ]
    }
    assert rx(p, src, rp).overall is Verdict.PASS
