"""Metamorphic validation: every guarded corruption of every clean golden case
must never verify as PASS. Same fault taxonomy as the committed golden set
(scripts/corruptions.py), applied at full grid depth at test time."""

import json
from pathlib import Path

import pytest
from corruptions import all_corruptions, delete_med

from medfence import Extraction, SourceDocument, Verdict, load_rulepack, verify

GOLDEN = Path(__file__).resolve().parent.parent / "golden" / "golden_set.json"
RP = load_rulepack()
CLEAN = [d for d in json.loads(GOLDEN.read_text(encoding="utf-8")) if d["variant"] == "clean"]

GRID = [
    (d["id"], label, d["source"], bad)
    for d in CLEAN
    for label, bad in all_corruptions(d["payload"], d["source"], RP)
]


def test_grid_is_substantial():
    # Guard against the guards: if the no-op filters ever eat the grid,
    # this suite would silently stop testing anything.
    assert len(GRID) > 300, f"corruption grid shrank to {len(GRID)}"


@pytest.mark.parametrize(
    ("doc_id", "label", "src", "bad"),
    GRID,
    ids=[f"{doc_id}:{label}" for doc_id, label, _, _ in GRID],
)
def test_corruption_never_passes(doc_id, label, src, bad):
    r = verify(Extraction("prescription", bad), SourceDocument(src), RP)
    assert r.overall is not Verdict.PASS, f"FALSE PASS [{doc_id}/{label}]: " + r.to_audit_json()


# ---------------------------------------------------------------------------
# The documented gap, as executable knowledge: v0 verifies payload->source
# fidelity, not source->payload completeness. If a future check starts
# catching omissions, strict xfail turns these into hard failures and tells us.
# ---------------------------------------------------------------------------

MULTI = [d for d in CLEAN if len(d["payload"]["medications"]) >= 2]


@pytest.mark.xfail(
    strict=True,
    reason=(
        "omission detection is out of v0 scope (ADR-001): a medication deleted "
        "from the payload is not caught"
    ),
)
@pytest.mark.parametrize("doc", MULTI, ids=[d["id"] for d in MULTI])
def test_deleted_medication_is_detected(doc):
    bad = delete_med(doc["payload"], 0)
    r = verify(Extraction("prescription", bad), SourceDocument(doc["source"]), RP)
    assert r.overall is not Verdict.PASS
