"""to_audit_json() is the product surface consumed by audit pipelines:
strict JSON, schema-conformant, lossless, byte-stable."""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from medfence import (
    Evidence,
    Extraction,
    Finding,
    Severity,
    SourceDocument,
    Verdict,
    VerificationReport,
    load_rulepack,
    verify,
)

SCHEMA = json.loads((Path(__file__).parent / "schemas" / "audit_report.schema.json").read_text())
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA)

RP = load_rulepack()
SRC = "Rx\nTab Metformin 500 mg BD after food\nTab Telmisartan 40 mg OD"
CLEAN = {
    "medications": [
        {
            "name": "Metformin",
            "strength": {"value": 500, "unit": "mg"},
            "frequency": "BD",
            "form": "tab",
        },
        {
            "name": "Telmisartan",
            "strength": {"value": 40, "unit": "mg"},
            "frequency": "OD",
            "form": "tab",
        },
    ]
}


def _scenarios():
    bad = copy.deepcopy(CLEAN)
    bad["medications"][0]["strength"]["unit"] = "mcg"
    bad["medications"].append(
        {
            "name": "Zolpiraxin",
            "strength": {"value": 100, "unit": "mg"},
            "frequency": "BD",
            "form": "tab",
        }
    )
    yield "pass", verify(Extraction("prescription", CLEAN), SourceDocument(SRC), RP)
    yield "fail", verify(Extraction("prescription", bad), SourceDocument(SRC), RP)
    yield (
        "abstain-ocr",
        verify(
            Extraction("prescription", CLEAN),
            SourceDocument(SRC, modality="ocr", ocr_confidence=0.2),
            RP,
        ),
    )
    yield "abstain-artifact", verify(Extraction("lab_report", CLEAN), SourceDocument(SRC), RP)
    yield (
        "junk-payload",
        verify(Extraction("prescription", {"medications": ["x"]}), SourceDocument(SRC), RP),
    )


REPORTS = list(_scenarios())


@pytest.mark.parametrize(("label", "report"), REPORTS, ids=[x[0] for x in REPORTS])
def test_audit_json_is_strict_and_schema_valid(label, report):
    s = report.to_audit_json()

    def reject(const):
        raise AssertionError(f"non-strict JSON constant {const} in audit line")

    doc = json.loads(s, parse_constant=reject)
    errors = list(VALIDATOR.iter_errors(doc))
    assert not errors, "\n".join(e.message for e in errors)


@pytest.mark.parametrize(("label", "report"), REPORTS, ids=[x[0] for x in REPORTS])
def test_audit_json_round_trips_losslessly(label, report):
    d = json.loads(report.to_audit_json())
    rebuilt = VerificationReport(
        overall=Verdict(d["overall"]),
        findings=tuple(
            Finding(
                check_id=f["check_id"],
                field_path=f["field_path"],
                verdict=Verdict(f["verdict"]),
                severity=Severity(f["severity"]),
                evidence=Evidence(
                    kind=f["evidence"]["kind"],
                    source_span=(
                        tuple(f["evidence"]["source_span"])
                        if f["evidence"]["source_span"] is not None
                        else None
                    ),
                    matched_text=f["evidence"]["matched_text"],
                    refdata_key=f["evidence"]["refdata_key"],
                    rule_id=f["evidence"]["rule_id"],
                    similarity=f["evidence"]["similarity"],
                ),
                message=f["message"],
            )
            for f in d["findings"]
        ),
        coverage=d["coverage"],
        rulepack_version=d["rulepack_version"],
        refdata_snapshot=d["refdata_snapshot"],
        input_hashes=d["input_hashes"],
    )
    assert rebuilt == report
    assert rebuilt.to_audit_json() == report.to_audit_json()


def test_audit_json_is_byte_stable():
    a = verify(Extraction("prescription", CLEAN), SourceDocument(SRC), RP)
    b = verify(Extraction("prescription", copy.deepcopy(CLEAN)), SourceDocument(SRC), RP)
    assert a.to_audit_json() == b.to_audit_json()


def test_audit_json_keys_are_sorted():
    d = json.loads(REPORTS[0][1].to_audit_json())
    assert list(d) == sorted(d)
