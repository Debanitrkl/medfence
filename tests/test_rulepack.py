"""Rulepack loading + reference-bundle schema validation.

The bundle-schema tests are load-bearing: they make "the data grows, the
contract stays stable" enforceable (e.g. a future entry with unit "IU" or an
alias colliding across two drugs is caught here, not in production)."""

import re

from medfence import load_rulepack
from medfence.normalize import norm_text, norm_unit, try_norm_number

SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")


def test_load_default(rp):
    assert rp.version.startswith("rulepack-")
    assert SHA256.match(rp.refdata_snapshot)
    assert rp.drugs


def test_snapshot_stable_across_loads(rp):
    assert load_rulepack().refdata_snapshot == rp.refdata_snapshot


def test_alias_map_includes_canonical_and_brands(rp):
    assert rp.aliases["paracetamol"] == "paracetamol"
    assert rp.aliases["dolo"] == "paracetamol"


def test_thresholds_in_unit_interval(rp):
    for t in (
        rp.coverage_threshold,
        rp.name_fuzzy_pass,
        rp.name_fuzzy_abstain,
        rp.refdata_fuzzy_pass,
        rp.ocr_confidence_floor,
    ):
        assert 0.0 <= t <= 1.0
    assert rp.name_fuzzy_abstain < rp.name_fuzzy_pass


# ---------------- bundle schema ----------------


def test_bundle_strengths_are_canonical(rp):
    for canon, rec in rp.drugs.items():
        for s in rec["strengths"]:
            assert try_norm_number(s["value"]) is not None, f"{canon}: {s}"
            assert norm_unit(s["unit"]) == s["unit"], (
                f"{canon}: bundle unit {s['unit']!r} is not canonical"
            )


def test_bundle_forms_are_normalized(rp):
    for canon, rec in rp.drugs.items():
        for f in rec["forms"]:
            assert norm_text(f) == f, f"{canon}: form {f!r} not normalized"


def test_no_alias_collides_across_drugs(rp):
    seen: dict[str, str] = {}
    for canon, rec in rp.drugs.items():
        for a in [canon, *rec.get("aliases", [])]:
            t = norm_text(a)
            assert seen.setdefault(t, canon) == canon, (
                f"alias {t!r} maps to both {seen[t]} and {canon}"
            )
