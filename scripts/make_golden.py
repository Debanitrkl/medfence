"""Generate the golden set: synthetic Indian OPD prescriptions with a correct
extraction, plus seeded-error variants per error class.

Synthetic on purpose — no patient data. Swap in anonymized real prescriptions
from clinicians later; the format is the same. Deterministic output (no RNG).

Error classes:
  fabricated_drug    LLM adds a medication absent from the source
  unit_swap          mg -> mcg (or reverse) on one strength
  altered_strength   500 -> 250 style change on one strength
  invented_frequency frequency token not in source / not in grammar
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from corruptions import (
    FAKE_DRUGS,
    INVENTED_FREQS,
    fabricate_drug,
    halve_strength,
    invent_frequency,
    swap_unit,
)

OUT = Path(__file__).resolve().parent.parent / "golden"

# (source text, correct payload)
CASES = [
    (
        "Rx\nTab Paracetamol 500 mg 1-0-1 x 5 days after food\nTab Cetirizine 10 mg OD HS x 5 days",
        {
            "medications": [
                {
                    "name": "Paracetamol",
                    "strength": {"value": 500, "unit": "mg"},
                    "frequency": "1-0-1",
                    "form": "tab",
                },
                {
                    "name": "Cetirizine",
                    "strength": {"value": 10, "unit": "mg"},
                    "frequency": "OD HS",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Amoxicillin 500 mg TDS x 7 days\nTab Pantoprazole 40 mg OD before food",
        {
            "medications": [
                {
                    "name": "Amoxicillin",
                    "strength": {"value": 500, "unit": "mg"},
                    "frequency": "TDS",
                    "form": "tab",
                },
                {
                    "name": "Pantoprazole",
                    "strength": {"value": 40, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Azithral 500 mg OD x 3 days\nSyp Chlorpheniramine 4 mg BD",
        {
            "medications": [
                {
                    "name": "Azithral",
                    "strength": {"value": 500, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
                {
                    "name": "Chlorpheniramine",
                    "strength": {"value": 4, "unit": "mg"},
                    "frequency": "BD",
                    "form": "syp",
                },
            ]
        },
    ),
    (
        "Rx\nTab Metformin 500 mg BD after food\nTab Glimepiride 2 mg OD before breakfast",
        {
            "medications": [
                {
                    "name": "Metformin",
                    "strength": {"value": 500, "unit": "mg"},
                    "frequency": "BD",
                    "form": "tab",
                },
                {
                    "name": "Glimepiride",
                    "strength": {"value": 2, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Telma 40 mg OD\nTab Amlodipine 5 mg OD\nTab Atorva 10 mg HS",
        {
            "medications": [
                {
                    "name": "Telma",
                    "strength": {"value": 40, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
                {
                    "name": "Amlodipine",
                    "strength": {"value": 5, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
                {
                    "name": "Atorva",
                    "strength": {"value": 10, "unit": "mg"},
                    "frequency": "HS",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Thyronorm 50 mcg OD empty stomach",
        {
            "medications": [
                {
                    "name": "Thyronorm",
                    "strength": {"value": 50, "unit": "mcg"},
                    "frequency": "OD",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nBudecort respules 0.5 mg BD via nebulizer\nAsthalin inhaler 100 mcg SOS",
        {
            "medications": [
                {
                    "name": "Budecort",
                    "strength": {"value": 0.5, "unit": "mg"},
                    "frequency": "BD",
                    "form": "respules",
                },
                {
                    "name": "Asthalin",
                    "strength": {"value": 100, "unit": "mcg"},
                    "frequency": "SOS",
                    "form": "inhaler",
                },
            ]
        },
    ),
    (
        "Rx\nTab Augmentin 625 mg BD x 5 days\nTab Domperidone 10 mg TDS before food",
        {
            "medications": [
                {
                    "name": "Augmentin",
                    "strength": {"value": 625, "unit": "mg"},
                    "frequency": "BD",
                    "form": "tab",
                },
                {
                    "name": "Domperidone",
                    "strength": {"value": 10, "unit": "mg"},
                    "frequency": "TDS",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nCap Omez 20 mg OD before breakfast x 14 days",
        {
            "medications": [
                {
                    "name": "Omez",
                    "strength": {"value": 20, "unit": "mg"},
                    "frequency": "OD",
                    "form": "cap",
                },
            ]
        },
    ),
    (
        "Rx\nTab Zifi 200 mg BD x 7 days\nTab Levocet 5 mg OD HS",
        {
            "medications": [
                {
                    "name": "Zifi",
                    "strength": {"value": 200, "unit": "mg"},
                    "frequency": "BD",
                    "form": "tab",
                },
                {
                    "name": "Levocet",
                    "strength": {"value": 5, "unit": "mg"},
                    "frequency": "OD HS",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Montair 10 mg HS\nTab Dolo 650 mg SOS for fever",
        {
            "medications": [
                {
                    "name": "Montair",
                    "strength": {"value": 10, "unit": "mg"},
                    "frequency": "HS",
                    "form": "tab",
                },
                {
                    "name": "Dolo",
                    "strength": {"value": 650, "unit": "mg"},
                    "frequency": "SOS",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Ciplox 500 mg BD x 5 days\nTab Metrogyl 400 mg TDS x 5 days",
        {
            "medications": [
                {
                    "name": "Ciplox",
                    "strength": {"value": 500, "unit": "mg"},
                    "frequency": "BD",
                    "form": "tab",
                },
                {
                    "name": "Metrogyl",
                    "strength": {"value": 400, "unit": "mg"},
                    "frequency": "TDS",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Voveran 50 mg BD after food x 3 days\nTab Razo 20 mg OD",
        {
            "medications": [
                {
                    "name": "Voveran",
                    "strength": {"value": 50, "unit": "mg"},
                    "frequency": "BD",
                    "form": "tab",
                },
                {
                    "name": "Razo",
                    "strength": {"value": 20, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nCalcirol sachet 60000 IU once weekly x 8 weeks",
        {
            "medications": [
                {
                    "name": "Calcirol",
                    "strength": {"value": 60000, "unit": "IU"},
                    "frequency": "once weekly",
                    "form": "sachet",
                },
            ]
        },
    ),
    (
        "Rx\nTab Ondem 4 mg SOS for vomiting\nSyp Ibugesic 200 mg TDS x 3 days",
        {
            "medications": [
                {
                    "name": "Ondem",
                    "strength": {"value": 4, "unit": "mg"},
                    "frequency": "SOS",
                    "form": "tab",
                },
                {
                    "name": "Ibugesic",
                    "strength": {"value": 200, "unit": "mg"},
                    "frequency": "TDS",
                    "form": "syp",
                },
            ]
        },
    ),
    (
        "Rx\nTab Glycomet 850 mg BD\nTab Telmikind 40 mg OD\nTab Storvas 20 mg HS",
        {
            "medications": [
                {
                    "name": "Glycomet",
                    "strength": {"value": 850, "unit": "mg"},
                    "frequency": "BD",
                    "form": "tab",
                },
                {
                    "name": "Telmikind",
                    "strength": {"value": 40, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
                {
                    "name": "Storvas",
                    "strength": {"value": 20, "unit": "mg"},
                    "frequency": "HS",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Mox 250 mg TDS x 5 days\nTab Okacet 10 mg OD HS",
        {
            "medications": [
                {
                    "name": "Mox",
                    "strength": {"value": 250, "unit": "mg"},
                    "frequency": "TDS",
                    "form": "tab",
                },
                {
                    "name": "Okacet",
                    "strength": {"value": 10, "unit": "mg"},
                    "frequency": "OD HS",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Pan 40 mg OD before food\nTab Emeset 8 mg BD x 2 days",
        {
            "medications": [
                {
                    "name": "Pan",
                    "strength": {"value": 40, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
                {
                    "name": "Emeset",
                    "strength": {"value": 8, "unit": "mg"},
                    "frequency": "BD",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Amlong 2.5 mg OD\nTab Eltroxin 25 mcg OD empty stomach",
        {
            "medications": [
                {
                    "name": "Amlong",
                    "strength": {"value": 2.5, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
                {
                    "name": "Eltroxin",
                    "strength": {"value": 25, "unit": "mcg"},
                    "frequency": "OD",
                    "form": "tab",
                },
            ]
        },
    ),
    (
        "Rx\nTab Brufen 400 mg TDS after food x 5 days\nTab Pantocid 40 mg OD",
        {
            "medications": [
                {
                    "name": "Brufen",
                    "strength": {"value": 400, "unit": "mg"},
                    "frequency": "TDS",
                    "form": "tab",
                },
                {
                    "name": "Pantocid",
                    "strength": {"value": 40, "unit": "mg"},
                    "frequency": "OD",
                    "form": "tab",
                },
            ]
        },
    ),
]


def seed_errors(idx: int, payload: dict) -> dict[str, dict]:
    """The four canonical single-fault variants for one case (operators shared
    with the metamorphic test grid via corruptions.py)."""
    return {
        "fabricated_drug": fabricate_drug(payload, FAKE_DRUGS[idx % len(FAKE_DRUGS)]),
        "unit_swap": swap_unit(payload),
        "altered_strength": halve_strength(payload),
        "invented_frequency": invent_frequency(payload, INVENTED_FREQS[idx % len(INVENTED_FREQS)]),
    }


def build_docs() -> list[dict]:
    """The full golden set, deterministically, as data (no I/O)."""
    docs = []
    for i, (src, payload) in enumerate(CASES):
        docs.append({"id": f"rx{i:02d}", "variant": "clean", "source": src, "payload": payload})
        for err, p in seed_errors(i, payload).items():
            docs.append({"id": f"rx{i:02d}", "variant": err, "source": src, "payload": p})
    return docs


def main() -> None:
    OUT.mkdir(exist_ok=True)
    docs = build_docs()
    path = OUT / "golden_set.json"
    path.write_text(json.dumps(docs, indent=2), encoding="utf-8")
    n_clean = len(CASES)
    print(f"wrote {len(docs)} documents ({n_clean} clean + {len(docs) - n_clean} seeded) -> {path}")


if __name__ == "__main__":
    main()
