"""The golden-set benchmark as a hard CI gate.

false-PASS == 0 and clean-pass == 100% are not aspirations printed in a table;
they are assertions that fail the build."""

import benchmark
import make_golden
import pytest


@pytest.fixture(scope="module")
def golden_eval(rp, golden_docs):
    return benchmark.evaluate(golden_docs, rp)


@pytest.mark.golden
def test_false_pass_is_zero(golden_eval):
    # THE metric. A seeded-error document that verifies as PASS is a broken fence.
    assert golden_eval.false_passes == []


@pytest.mark.golden
def test_clean_pass_rate_is_100(golden_eval):
    assert golden_eval.clean_friction == []


@pytest.mark.golden
def test_every_variant_class_present(golden_eval):
    assert set(benchmark.VARIANT_ORDER) <= set(golden_eval.per_variant)
    for variant in benchmark.VARIANT_ORDER:
        assert sum(golden_eval.per_variant[variant].values()) == 20


@pytest.mark.golden
def test_committed_golden_set_matches_generator(golden_docs):
    # Drift check: the committed JSON must be exactly what make_golden produces.
    assert make_golden.build_docs() == golden_docs
