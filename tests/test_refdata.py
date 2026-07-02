"""Family R — reference validity: weak hit is ABSTAIN, never PASS."""

import pytest

from medfence import Rulepack, Verdict
from medfence.checks.refdata import check_refdata


def one(findings, check_id):
    hits = [f for f in findings if f.check_id == check_id]
    assert len(hits) == 1, f"expected exactly one {check_id}, got {hits}"
    return hits[0]


# ---------------- drug_exists ----------------


def test_exact_brand_alias_resolves(rp):
    f = one(check_refdata([{"name": "Dolo"}], rp), "refdata.drug_exists")
    assert f.verdict is Verdict.PASS
    assert f.evidence.refdata_key == "paracetamol"
    assert f.evidence.similarity == 1.0


def test_close_typo_still_resolves(rp):
    f = one(check_refdata([{"name": "Paracetamoll"}], rp), "refdata.drug_exists")
    assert f.verdict is Verdict.PASS
    assert f.evidence.refdata_key == "paracetamol"


def test_weak_hit_abstains_never_passes(rp):
    f = one(check_refdata([{"name": "Paracet"}], rp), "refdata.drug_exists")
    assert f.verdict is Verdict.ABSTAIN


def test_no_match_at_all_still_carries_evidence(rp):
    # Invariant 3: even a zero-similarity lookup must produce a rule evidence,
    # never an empty refdata_entry.
    f = one(check_refdata([{"name": "999"}], rp), "refdata.drug_exists")
    assert f.verdict is Verdict.ABSTAIN
    assert f.evidence.rule_id == "no_refdata_match" or f.evidence.refdata_key


def test_lookup_is_deterministic(rp):
    a = check_refdata([{"name": "Cetirizin"}], rp)
    b = check_refdata([{"name": "Cetirizin"}], rp)
    assert a == b


# ---------------- dose_in_range (marketed strengths, not clinical dosing) ----------------


def test_marketed_strength_passes(rp):
    meds = [{"name": "Paracetamol", "strength": {"value": 500, "unit": "mg"}}]
    assert one(check_refdata(meds, rp), "refdata.dose_in_range").verdict is Verdict.PASS


def test_unmarketed_strength_fails(rp):
    meds = [{"name": "Paracetamol", "strength": {"value": 300, "unit": "mg"}}]
    assert one(check_refdata(meds, rp), "refdata.dose_in_range").verdict is Verdict.FAIL


def test_unit_swap_is_not_marketed(rp):
    meds = [{"name": "Paracetamol", "strength": {"value": 500, "unit": "mcg"}}]
    assert one(check_refdata(meds, rp), "refdata.dose_in_range").verdict is Verdict.FAIL


def test_unresolved_drug_strength_abstains(rp):
    meds = [{"name": "Zorvantrix", "strength": {"value": 500, "unit": "mg"}}]
    f = one(check_refdata(meds, rp), "refdata.dose_in_range")
    assert f.verdict is Verdict.ABSTAIN
    assert f.evidence.rule_id == "drug_unresolved"


def test_unparseable_value_abstains(rp):
    meds = [{"name": "Paracetamol", "strength": {"value": "half", "unit": "mg"}}]
    f = one(check_refdata(meds, rp), "refdata.dose_in_range")
    assert f.verdict is Verdict.ABSTAIN


def test_bundle_units_are_normalized_before_compare():
    # A future bundle entry with unit "Mg" must not silently break matching.
    rp2 = Rulepack(
        version="test",
        coverage_threshold=0.6,
        name_fuzzy_pass=0.88,
        name_fuzzy_abstain=0.65,
        refdata_fuzzy_pass=0.9,
        ocr_confidence_floor=0.5,
        drugs={
            "testol": {
                "salt": "testol",
                "forms": ["tab"],
                "aliases": [],
                "strengths": [{"value": "5", "unit": "Mg"}],
            }
        },
        aliases={"testol": "testol"},
        refdata_snapshot="sha256:" + "0" * 64,
    )
    meds = [{"name": "Testol", "strength": {"value": 5, "unit": "mg"}}]
    assert one(check_refdata(meds, rp2), "refdata.dose_in_range").verdict is Verdict.PASS


# ---------------- dose_form_valid / frequency_vocab ----------------


def test_known_form_passes(rp):
    meds = [{"name": "Paracetamol", "form": "tab"}]
    assert one(check_refdata(meds, rp), "refdata.dose_form_valid").verdict is Verdict.PASS


def test_unknown_form_fails_minor(rp):
    meds = [{"name": "Paracetamol", "form": "gummies"}]
    f = one(check_refdata(meds, rp), "refdata.dose_form_valid")
    assert f.verdict is Verdict.FAIL
    assert f.severity.value == "minor"


def test_frequency_vocab_verdicts(rp):
    ok = one(
        check_refdata([{"name": "Paracetamol", "frequency": "1-0-1"}], rp),
        "refdata.frequency_vocab",
    )
    bad = one(
        check_refdata([{"name": "Paracetamol", "frequency": "ZID"}], rp), "refdata.frequency_vocab"
    )
    assert ok.verdict is Verdict.PASS
    assert bad.verdict is Verdict.FAIL


@pytest.mark.parametrize(
    "meds",
    [
        [{"name": "Paracetamol", "strength": "500mg"}],  # strength not an object
        [{"name": "Paracetamol", "strength": {"value": None, "unit": "mg"}}],
    ],
)
def test_malformed_strength_shapes_do_not_crash(rp, meds):
    check_refdata(meds, rp)  # must not raise
