"""medfence demo: one prescription, three outcomes.

Run: python3 demo.py
"""

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from medfence import Extraction, SourceDocument, load_rulepack, verify

RP = load_rulepack()
SRC = "Rx\nTab Metformin 500 mg BD after food\nTab Telmisartan 40 mg OD"


def show(title: str, report) -> None:
    print(f"\n### {title}")
    print(f"overall={report.overall.value.upper()}  coverage={report.coverage}")
    for f in report.findings:
        if f.verdict.value != "pass":
            print(f"  [{f.verdict.value.upper():7}] {f.check_id:28} {f.field_path}")
            if f.message:
                print(f"            {f.message}")


faithful = {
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

# 1) Faithful extraction -> PASS
show("Faithful extraction", verify(Extraction("prescription", faithful), SourceDocument(SRC), RP))

# 2) Hallucinated unit swap (mg -> mcg) + fabricated drug -> FAIL
bad = copy.deepcopy(faithful)
bad["medications"][0]["strength"]["unit"] = "mcg"
bad["medications"].append(
    {
        "name": "Zolpiraxin",
        "strength": {"value": 100, "unit": "mg"},
        "frequency": "BD",
        "form": "tab",
    }
)
show("mcg swap + fabricated drug", verify(Extraction("prescription", bad), SourceDocument(SRC), RP))

# 3) Same faithful extraction, but garbage OCR confidence -> ABSTAIN (fail-closed)
show(
    "Low-confidence OCR source",
    verify(
        Extraction("prescription", faithful),
        SourceDocument(SRC, modality="ocr", ocr_confidence=0.31),
        RP,
    ),
)
