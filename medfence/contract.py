"""medfence contract types.

Invariants (see ADR-001):
  1. verify() performs no I/O; refdata is an immutable, content-hashed bundle.
  2. Identical (source, extraction, rulepack) -> bit-identical report.
  3. No finding without evidence. A check that cannot produce evidence ABSTAINs.
  4. Never mutate or "correct" the extraction. Flag, don't fix.
  5. Unknown fields / missing refdata -> ABSTAIN, never PASS.
  6. extractor_meta is recorded for audit but never influences a verdict.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Verdict(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    ABSTAIN = "abstain"


class Severity(str, Enum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"


@dataclass(frozen=True)
class SourceDocument:
    text: str
    modality: str = "text"  # "ocr" | "stt" | "text"
    ocr_confidence: float | None = None


@dataclass(frozen=True)
class Extraction:
    artifact_type: str  # v0: "prescription"
    payload: dict[str, Any]  # schema-validated LLM output
    extractor_meta: dict[str, Any] = field(default_factory=dict)  # recorded, never used in logic


@dataclass(frozen=True)
class Evidence:
    kind: str  # "source_span" | "refdata_entry" | "rule"
    source_span: tuple[int, int] | None = None
    matched_text: str | None = None
    refdata_key: str | None = None
    rule_id: str | None = None
    similarity: float | None = None


@dataclass(frozen=True)
class Finding:
    check_id: str
    field_path: str
    verdict: Verdict
    severity: Severity
    evidence: Evidence
    message: str = ""


@dataclass(frozen=True)
class VerificationReport:
    overall: Verdict
    findings: tuple[Finding, ...]
    coverage: float
    rulepack_version: str
    refdata_snapshot: str
    input_hashes: dict[str, str]

    def to_audit_json(self) -> str:
        def enc(o: Any) -> str:
            if isinstance(o, Enum):
                return str(o.value)
            raise TypeError(type(o))

        d = asdict(self)
        # allow_nan=False: the audit line must always be strict, portable JSON.
        return json.dumps(d, default=enc, sort_keys=True, separators=(",", ":"), allow_nan=False)


def canonical_hash(obj: Any) -> str:
    if isinstance(obj, str):
        raw = obj.encode("utf-8")
    else:
        try:
            raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError):
            # Non-JSON-serializable payloads (mixed-type keys, exotic values) still
            # need a deterministic fingerprint so the report can be produced instead
            # of crashing; the shape guard in verify() ABSTAINs such inputs anyway.
            raw = repr(obj).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def aggregate(findings: list[Finding], coverage: float, coverage_threshold: float) -> Verdict:
    """Fail-closed aggregation per ADR-001.

    FAIL   if any critical/major finding FAILs.
    ABSTAIN if none fail but any critical/major finding ABSTAINs,
            or coverage < threshold.
    PASS   otherwise.
    Minor findings never change the overall verdict.
    """
    gate = [f for f in findings if f.severity in (Severity.CRITICAL, Severity.MAJOR)]
    if any(f.verdict is Verdict.FAIL for f in gate):
        return Verdict.FAIL
    if any(f.verdict is Verdict.ABSTAIN for f in gate):
        return Verdict.ABSTAIN
    if coverage < coverage_threshold:
        return Verdict.ABSTAIN
    return Verdict.PASS
