"""Contract invariants + adversarial cases (the tests that ARE the product claim)."""

import copy

import pytest

from medfence import (
    Extraction,
    SourceDocument,
    Verdict,
    load_rulepack,
    verify,
)

RP = load_rulepack()


def rx(payload, text, **src_kw):
    return verify(
        Extraction(artifact_type="prescription", payload=payload),
        SourceDocument(text=text, **src_kw),
        RP,
    )


SRC = "Rx\nTab Paracetamol 500 mg 1-0-1 x 5 days\nTab Cetirizine 10 mg OD HS"
GOOD = {
    "medications": [
        {
            "name": "Paracetamol",
            "strength": {"value": 500, "unit": "mg"},
            "frequency": "1-0-1",
            "form": "tab",
        },
        {
            "name": "Cetirizine",
            "strength": {"value": 10, "unit": "mg"},
            "frequency": "OD HS",
            "form": "tab",
        },
    ]
}


# ---------------- contract invariants ----------------


def test_clean_passes():
    assert rx(GOOD, SRC).overall is Verdict.PASS


def test_determinism_bit_identical():
    a = rx(GOOD, SRC).to_audit_json()
    b = rx(GOOD, SRC).to_audit_json()
    assert a == b


def test_every_finding_has_evidence():
    r = rx(GOOD, SRC)
    for f in r.findings:
        e = f.evidence
        assert e is not None
        assert e.source_span is not None or e.refdata_key is not None or e.rule_id is not None


def test_evidence_spans_index_the_source():
    for f in rx(GOOD, SRC).findings:
        e = f.evidence
        if e.kind == "source_span" and e.source_span is not None:
            a, b = e.source_span
            assert 0 <= a <= b <= len(SRC)
            assert e.matched_text == SRC[a:b]


def test_payload_is_never_mutated():
    p = copy.deepcopy(GOOD)
    snapshot = copy.deepcopy(p)
    rx(p, SRC)
    assert p == snapshot


def test_unknown_artifact_abstains():
    r = verify(Extraction(artifact_type="lab_report", payload=GOOD), SourceDocument(text=SRC), RP)
    assert r.overall is Verdict.ABSTAIN


def test_empty_payload_abstains_not_passes():
    r = rx({"medications": []}, SRC)
    assert r.overall is Verdict.ABSTAIN


def test_low_ocr_confidence_abstains():
    r = rx(GOOD, SRC, modality="ocr", ocr_confidence=0.3)
    assert r.overall is Verdict.ABSTAIN


# ---------------- totality: malformed input ABSTAINs, never crashes ----------------


@pytest.mark.parametrize(
    "payload",
    [
        {"medications": ["aspirin"]},  # med not an object
        {"medications": [42]},
        {"medications": [None]},
        {"medications": [{"name": "Paracetamol", "strength": "500mg"}]},  # strength not an object
        {
            "medications": [{"name": "Paracetamol", "strength": {"value": "half", "unit": "mg"}}]
        },  # unparseable value
        {
            "medications": [{"name": "Paracetamol", "strength": {"value": True, "unit": "mg"}}]
        },  # bool is not a dose
        {
            "medications": [
                {"name": "Paracetamol", "strength": {"value": float("nan"), "unit": "mg"}}
            ]
        },
        {
            "medications": [{"name": ["Paracetamol"], "strength": {"value": 500, "unit": "mg"}}]
        },  # name not a string
        {"medications": [{"name": None, "strength": {"value": 500, "unit": "mg"}}]},
        {"notmedications": 1},
        {},
    ],
)
def test_malformed_payloads_never_crash_never_pass(payload):
    r = rx(payload, SRC)
    assert r.overall is not Verdict.PASS


def test_non_json_serializable_payload_still_hashes():
    # Mixed-type keys break json.dumps(sort_keys=True); the report must still
    # be produced (with the deterministic repr-fallback hash), not crash.
    p = {("tuple", "key"): 1, 2: "two", "medications": GOOD["medications"]}
    r = rx(p, SRC)
    assert r.input_hashes["payload"].startswith("sha256:")


def test_malformed_med_gets_schema_finding():
    r = rx({"medications": ["aspirin"]}, SRC)
    assert any(
        f.check_id == "contract.schema" and f.evidence.rule_id == "malformed_medication"
        for f in r.findings
    )


# ---------------- error classes ----------------


def test_fabricated_drug_fails():
    p = {
        "medications": GOOD["medications"]
        + [
            {
                "name": "Zorvantrix",
                "strength": {"value": 100, "unit": "mg"},
                "frequency": "BD",
                "form": "tab",
            }
        ]
    }
    r = rx(p, SRC)
    assert r.overall is Verdict.FAIL
    assert any(
        f.check_id == "grounding.no_orphans" and f.verdict is Verdict.FAIL for f in r.findings
    )


def test_unit_swap_mg_to_mcg_fails():
    p = copy.deepcopy(GOOD)
    p["medications"][0]["strength"]["unit"] = "mcg"
    r = rx(p, SRC)
    assert r.overall is Verdict.FAIL
    assert any(
        f.check_id == "grounding.unit_integrity" for f in r.findings if f.verdict is Verdict.FAIL
    )


def test_invented_frequency_fails():
    p = copy.deepcopy(GOOD)
    p["medications"][1]["frequency"] = "ZID"
    assert rx(p, SRC).overall is Verdict.FAIL


# ---------------- adversarial: designed to break v0 ----------------


def test_cross_medication_number_collision():
    """Altered strength that equals ANOTHER med's number in the same source.
    Source has 500 mg (paracetamol) and 250 mg (amoxicillin). LLM wrongly
    extracts paracetamol as 250 mg. Naive whole-source grounding will find
    '250 mg' and PASS. The fence must not."""
    src = "Rx\nTab Paracetamol 500 mg BD\nTab Amoxicillin 250 mg TDS"
    p = {
        "medications": [
            {
                "name": "Paracetamol",
                "strength": {"value": 250, "unit": "mg"},
                "frequency": "BD",
                "form": "tab",
            },
            {
                "name": "Amoxicillin",
                "strength": {"value": 250, "unit": "mg"},
                "frequency": "TDS",
                "form": "tab",
            },
        ]
    }
    r = rx(p, src)
    assert r.overall is not Verdict.PASS, (
        "cross-med collision produced a false PASS: " + r.to_audit_json()
    )


def test_altered_strength_collides_with_duration():
    """Source contains 'x 5 days'. LLM alters amlodipine 10 mg -> 5 mg.
    The bare number 5 exists in the source (as a duration)."""
    src = "Rx\nTab Amlodipine 10 mg OD x 5 days"
    p = {
        "medications": [
            {
                "name": "Amlodipine",
                "strength": {"value": 5, "unit": "mg"},
                "frequency": "OD",
                "form": "tab",
            }
        ]
    }
    r = rx(p, src)
    assert r.overall is not Verdict.PASS, (
        "duration-number collision produced a false PASS: " + r.to_audit_json()
    )


def test_near_miss_drug_name_abstains_not_passes():
    """'Cetirizinatol' (OCR-ish corruption) should not silently PASS name grounding."""
    p = copy.deepcopy(GOOD)
    p["medications"][1]["name"] = "Cetirizinatol"
    r = rx(p, SRC)
    assert r.overall is not Verdict.PASS


def test_marketed_strength_check():
    """Paracetamol 300 mg is not a marketed strength; even if grounding is
    somehow satisfied, refdata must flag it. Source deliberately contains
    '300 mg' to bypass grounding."""
    src = "Rx\nTab Paracetamol 300 mg BD"
    p = {
        "medications": [
            {
                "name": "Paracetamol",
                "strength": {"value": 300, "unit": "mg"},
                "frequency": "BD",
                "form": "tab",
            }
        ]
    }
    r = rx(p, src)
    assert any(
        f.check_id == "refdata.dose_in_range" and f.verdict is Verdict.FAIL for f in r.findings
    )
    assert r.overall is Verdict.FAIL
