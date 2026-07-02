"""Hypothesis property suite — the contract invariants under generated inputs."""

import copy

from corruptions import all_corruptions
from hypothesis import assume, given
from hypothesis import strategies as st
from strategies import RP, clean_cases, junk_payloads, source_texts

from medfence import Extraction, SourceDocument, Verdict, verify
from medfence.contract import Evidence, Finding, Severity, aggregate
from medfence.normalize import UNIT_ALIASES, norm_text, norm_unit

# ---------------------------------------------------------------------------
# 1. verify() is a TOTAL, fail-closed, non-mutating function over junk.
# ---------------------------------------------------------------------------


@given(payload=junk_payloads, text=source_texts)
def test_verify_total_fail_closed_no_mutation(payload, text):
    snapshot = copy.deepcopy(payload)
    r = verify(Extraction("prescription", payload), SourceDocument(text), RP)
    assert payload == snapshot  # invariant 4: never mutate the extraction
    for f in r.findings:  # invariant 3: no finding without evidence
        e = f.evidence
        assert e.source_span is not None or e.refdata_key is not None or e.rule_id is not None, f
    meds = payload.get("medications")
    well_formed = isinstance(meds, list) and meds and all(isinstance(m, dict) for m in meds)
    if not well_formed:
        assert r.overall is not Verdict.PASS  # invariant 5: junk never PASSes


# ---------------------------------------------------------------------------
# 2. Bit-identical determinism (invariant 2), including the serialized form.
# ---------------------------------------------------------------------------


@given(case=clean_cases())
def test_bit_identical_reports(case):
    src, payload = case
    r1 = verify(Extraction("prescription", payload), SourceDocument(src), RP)
    r2 = verify(Extraction("prescription", copy.deepcopy(payload)), SourceDocument(src), RP)
    assert r1 == r2
    assert r1.to_audit_json() == r2.to_audit_json()


# ---------------------------------------------------------------------------
# 3. Clean-by-construction cases PASS; any drawn corruption must not.
#    (The generative twin of the golden-set benchmark.)
# ---------------------------------------------------------------------------


@given(case=clean_cases(), data=st.data())
def test_corrupting_a_passing_extraction_never_yields_pass(case, data):
    src, payload = case
    base = verify(Extraction("prescription", payload), SourceDocument(src), RP)
    assert base.overall is Verdict.PASS, base.to_audit_json()
    ops = all_corruptions(payload, src, RP)
    assume(ops)
    label, bad = data.draw(st.sampled_from(ops))
    r = verify(Extraction("prescription", bad), SourceDocument(src), RP)
    assert r.overall is not Verdict.PASS, f"[{label}] " + r.to_audit_json()


@given(case=clean_cases())
def test_evidence_spans_index_the_source(case):
    src, payload = case
    r = verify(Extraction("prescription", payload), SourceDocument(src), RP)
    for f in r.findings:
        e = f.evidence
        if e.kind == "source_span" and e.source_span is not None:
            a, b = e.source_span
            assert 0 <= a <= b <= len(src)
            assert e.matched_text == src[a:b]


# ---------------------------------------------------------------------------
# 4. Unit canonicalization is decoration-stable; mg/mcg families NEVER merge.
# ---------------------------------------------------------------------------

_DECORATIONS = [str, str.upper, str.title, lambda s: f"  {s}\t"]


@given(alias=st.sampled_from(sorted(UNIT_ALIASES)), deco=st.sampled_from(_DECORATIONS))
def test_unit_alias_stable_under_decoration(alias, deco):
    assert norm_unit(deco(alias)) == UNIT_ALIASES[alias]


@given(
    a=st.sampled_from(sorted(k for k, v in UNIT_ALIASES.items() if v == "mg")),
    b=st.sampled_from(sorted(k for k, v in UNIT_ALIASES.items() if v == "mcg")),
)
def test_mg_mcg_families_never_merge(a, b):
    assert norm_unit(a) == "mg"
    assert norm_unit(b) == "mcg"


@given(s=st.text(max_size=80))
def test_norm_text_is_idempotent(s):
    assert norm_text(norm_text(s)) == norm_text(s)


# ---------------------------------------------------------------------------
# 5. Aggregation: worst-of oracle, order-invariant, monotone under new findings.
# ---------------------------------------------------------------------------

_ANY_FINDING = st.builds(
    Finding,
    check_id=st.just("t"),
    field_path=st.just("$"),
    message=st.just(""),
    verdict=st.sampled_from(list(Verdict)),
    severity=st.sampled_from(list(Severity)),
    evidence=st.just(Evidence(kind="rule", rule_id="t")),
)
_BADNESS = {Verdict.PASS: 0, Verdict.ABSTAIN: 1, Verdict.FAIL: 2}


@given(
    fs=st.lists(_ANY_FINDING, max_size=10),
    extra=_ANY_FINDING,
    cov=st.floats(0, 1),
    thr=st.floats(0, 1),
    rng=st.randoms(),
)
def test_aggregate_worst_of_order_invariant_monotone(fs, extra, cov, thr, rng):
    v = aggregate(fs, cov, thr)
    # Independent oracle, straight from the ADR-001 text.
    gate = [f for f in fs if f.severity is not Severity.MINOR]
    if any(f.verdict is Verdict.FAIL for f in gate):
        expected = Verdict.FAIL
    elif any(f.verdict is Verdict.ABSTAIN for f in gate) or cov < thr:
        expected = Verdict.ABSTAIN
    else:
        expected = Verdict.PASS
    assert v is expected
    # Order-invariance.
    shuffled = list(fs)
    rng.shuffle(shuffled)
    assert aggregate(shuffled, cov, thr) is v
    # Monotone: another finding can only keep or worsen the verdict.
    assert _BADNESS[aggregate([*fs, extra], cov, thr)] >= _BADNESS[v]
