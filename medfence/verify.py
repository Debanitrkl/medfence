"""medfence.verify — the single entrypoint.

verify(extraction, source, rulepack) -> VerificationReport

Pure function: no I/O, no clock, no network. Unknown artifact types ABSTAIN.
Convenience: omitting `rulepack` uses the bundled seed rulepack, loaded once per
process and cached (the bundle is immutable by contract, so the cache cannot go
stale); pass a rulepack explicitly to keep verify() strictly I/O-free.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from .checks.grounding import check_grounding
from .checks.refdata import check_refdata
from .contract import (
    Evidence,
    Extraction,
    Finding,
    Severity,
    SourceDocument,
    Verdict,
    VerificationReport,
    aggregate,
    canonical_hash,
)
from .normalize import try_norm_number
from .rulepack import Rulepack, load_rulepack

# Leaf fields of a prescription medication the harness knows how to check.
_CHECKABLE_LEAVES = ("name", "strength", "frequency", "form")

_default_rulepack = lru_cache(maxsize=1)(load_rulepack)


def _sanitize_meds(meds: list[Any]) -> tuple[list[dict[str, Any]], list[Finding]]:
    """Shape-guard the medications list (invariant: malformed input ABSTAINs,
    it never crashes and never PASSes). Returns a sanitized copy for the checks —
    the original payload is never mutated (invariant 4)."""
    findings: list[Finding] = []
    clean: list[dict[str, Any]] = []
    for i, med in enumerate(meds):
        base = f"$.medications[{i}]"
        if not isinstance(med, dict):
            findings.append(
                Finding(
                    "contract.schema",
                    base,
                    Verdict.ABSTAIN,
                    Severity.CRITICAL,
                    Evidence(kind="rule", rule_id="malformed_medication"),
                    "medication entry is not an object; cannot verify",
                )
            )
            clean.append({})
            continue
        m = dict(med)
        name = m.get("name")
        if name is not None and not isinstance(name, str):
            findings.append(
                Finding(
                    "contract.schema",
                    f"{base}.name",
                    Verdict.ABSTAIN,
                    Severity.CRITICAL,
                    Evidence(kind="rule", rule_id="malformed_name"),
                    f"name is {type(name).__name__}, not a string; cannot verify",
                )
            )
            m["name"] = None
        strength = m.get("strength")
        if strength is not None and not isinstance(strength, dict):
            findings.append(
                Finding(
                    "contract.schema",
                    f"{base}.strength",
                    Verdict.ABSTAIN,
                    Severity.CRITICAL,
                    Evidence(kind="rule", rule_id="malformed_strength"),
                    "strength is not an object of {value, unit}; cannot verify",
                )
            )
            m["strength"] = None
        elif isinstance(strength, dict):
            val = strength.get("value")
            if val is not None and try_norm_number(val) is None:
                findings.append(
                    Finding(
                        "contract.schema",
                        f"{base}.strength",
                        Verdict.ABSTAIN,
                        Severity.CRITICAL,
                        Evidence(kind="rule", rule_id="unparseable_value"),
                        f"strength value {val!r} is not a finite number; cannot verify",
                    )
                )
                m["strength"] = None
        clean.append(m)
    return clean, findings


def _coverage(meds: list[dict[str, Any]], findings: list[Finding]) -> float:
    """Fraction of present checkable leaves that received >= 1 finding."""
    present, covered_paths = 0, {f.field_path for f in findings}
    hit = 0
    for i, med in enumerate(meds):
        for leaf in _CHECKABLE_LEAVES:
            if med.get(leaf):
                present += 1
                if f"$.medications[{i}].{leaf}" in covered_paths:
                    hit += 1
    if present == 0:
        return 0.0
    return hit / present


def verify(
    extraction: Extraction,
    source: SourceDocument,
    rulepack: Rulepack | None = None,
) -> VerificationReport:
    rp = rulepack or _default_rulepack()
    hashes = {
        "source_text": canonical_hash(source.text),
        "payload": canonical_hash(extraction.payload),
    }

    if extraction.artifact_type != "prescription":
        f = Finding(
            "contract.artifact_type",
            "$",
            Verdict.ABSTAIN,
            Severity.CRITICAL,
            Evidence(kind="rule", rule_id="unknown_artifact_type"),
            f"artifact_type '{extraction.artifact_type}' not supported in v0",
        )
        return VerificationReport(
            Verdict.ABSTAIN, (f,), 0.0, rp.version, rp.refdata_snapshot, hashes
        )

    meds = extraction.payload.get("medications") if isinstance(extraction.payload, dict) else None
    if not isinstance(meds, list) or not meds:
        f = Finding(
            "contract.schema",
            "$.medications",
            Verdict.ABSTAIN,
            Severity.CRITICAL,
            Evidence(kind="rule", rule_id="schema_missing_medications"),
            "payload has no medications list; nothing to verify",
        )
        return VerificationReport(
            Verdict.ABSTAIN, (f,), 0.0, rp.version, rp.refdata_snapshot, hashes
        )

    safe_meds, findings = _sanitize_meds(meds)
    findings += check_grounding(source, safe_meds, rp)
    findings += check_refdata(safe_meds, rp)

    cov = _coverage(safe_meds, findings)
    overall = aggregate(findings, cov, rp.coverage_threshold)
    return VerificationReport(
        overall=overall,
        findings=tuple(findings),
        coverage=round(cov, 4),
        rulepack_version=rp.version,
        refdata_snapshot=rp.refdata_snapshot,
        input_hashes=hashes,
    )
