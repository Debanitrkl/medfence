"""Rulepack + reference-data bundle.

The bundle is an immutable JSON snapshot loaded once, content-hashed, and pinned
into every report. v0 ships a SEED bundle (common Indian OPD drugs) — a placeholder
for a proper CDSCO+NLEM+Jan Aushadhi normalization pass. The lookup contract is
stable; only the data grows.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .contract import canonical_hash
from .normalize import norm_text

DEFAULT_BUNDLE = Path(__file__).parent / "data" / "refdata_seed.json"


@dataclass(frozen=True)
class Rulepack:
    version: str
    coverage_threshold: float
    name_fuzzy_pass: float  # >= : name grounding PASS
    name_fuzzy_abstain: float  # >= : ABSTAIN band; below: FAIL (name not in source)
    refdata_fuzzy_pass: float  # >= : refdata entry match PASS
    ocr_confidence_floor: float  # source below this -> grounding checks ABSTAIN
    drugs: dict[str, Any]  # canonical name -> {salt, forms, strengths:[{value,unit}]}
    aliases: dict[str, str]  # normalized alias -> canonical name
    refdata_snapshot: str


def load_rulepack(bundle_path: Path | str = DEFAULT_BUNDLE) -> Rulepack:
    raw = Path(bundle_path).read_text(encoding="utf-8")
    data = json.loads(raw)
    drugs = data["drugs"]
    aliases: dict[str, str] = {}
    for canon, rec in drugs.items():
        aliases[norm_text(canon)] = canon
        for a in rec.get("aliases", []):
            aliases[norm_text(a)] = canon
    return Rulepack(
        version=data["version"],
        coverage_threshold=data["thresholds"]["coverage"],
        name_fuzzy_pass=data["thresholds"]["name_fuzzy_pass"],
        name_fuzzy_abstain=data["thresholds"]["name_fuzzy_abstain"],
        refdata_fuzzy_pass=data["thresholds"]["refdata_fuzzy_pass"],
        ocr_confidence_floor=data["thresholds"]["ocr_confidence_floor"],
        drugs=drugs,
        aliases=aliases,
        refdata_snapshot=canonical_hash(raw),
    )
