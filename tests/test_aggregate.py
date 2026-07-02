"""Fail-closed aggregation truth table (ADR-001).

FAIL   if any critical/major finding FAILs.
ABSTAIN if none fail but any critical/major finding ABSTAINs, or coverage < threshold.
PASS   otherwise. Minor findings never change the overall verdict — deliberately."""

from medfence.contract import Evidence, Finding, Severity, Verdict, aggregate


def mk(verdict: Verdict, severity: Severity) -> Finding:
    return Finding("t.check", "$", verdict, severity, Evidence(kind="rule", rule_id="t"))


def test_all_pass_with_coverage_passes():
    fs = [mk(Verdict.PASS, Severity.CRITICAL), mk(Verdict.PASS, Severity.MAJOR)]
    assert aggregate(fs, 1.0, 0.6) is Verdict.PASS


def test_critical_fail_fails():
    fs = [mk(Verdict.PASS, Severity.MAJOR), mk(Verdict.FAIL, Severity.CRITICAL)]
    assert aggregate(fs, 1.0, 0.6) is Verdict.FAIL


def test_major_fail_fails():
    assert aggregate([mk(Verdict.FAIL, Severity.MAJOR)], 1.0, 0.6) is Verdict.FAIL


def test_critical_abstain_abstains():
    fs = [mk(Verdict.PASS, Severity.MAJOR), mk(Verdict.ABSTAIN, Severity.CRITICAL)]
    assert aggregate(fs, 1.0, 0.6) is Verdict.ABSTAIN


def test_fail_beats_abstain():
    fs = [mk(Verdict.ABSTAIN, Severity.CRITICAL), mk(Verdict.FAIL, Severity.MAJOR)]
    assert aggregate(fs, 1.0, 0.6) is Verdict.FAIL


def test_low_coverage_downgrades_pass_to_abstain():
    fs = [mk(Verdict.PASS, Severity.CRITICAL)]
    assert aggregate(fs, 0.5, 0.6) is Verdict.ABSTAIN


def test_minor_fail_does_not_block_pass():
    # Deliberate per ADR-001: minor findings appear in the report but never
    # change the overall verdict.
    fs = [mk(Verdict.PASS, Severity.CRITICAL), mk(Verdict.FAIL, Severity.MINOR)]
    assert aggregate(fs, 1.0, 0.6) is Verdict.PASS


def test_minor_abstain_does_not_block_pass():
    fs = [mk(Verdict.PASS, Severity.CRITICAL), mk(Verdict.ABSTAIN, Severity.MINOR)]
    assert aggregate(fs, 1.0, 0.6) is Verdict.PASS


def test_no_findings_low_coverage_abstains():
    assert aggregate([], 0.0, 0.6) is Verdict.ABSTAIN
