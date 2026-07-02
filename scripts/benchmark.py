"""Run the golden set through verify() and print the README benchmark table.

Definitions:
  caught      seeded-error doc -> overall FAIL
  abstained   seeded-error doc -> overall ABSTAIN (routed to human; safe, not free)
  FALSE PASS  seeded-error doc -> overall PASS   (the number that must be 0)
  clean pass  clean doc -> PASS; clean docs that FAIL/ABSTAIN are friction cost.

Importable: evaluate() is the pure core, reused by tests/test_golden_gate.py as
a hard CI gate. The CLI exits 1 on any false PASS or clean-set friction.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from medfence import (
    Extraction,
    Rulepack,
    SourceDocument,
    Verdict,
    load_rulepack,
    verify,
)

GOLDEN = Path(__file__).resolve().parent.parent / "golden" / "golden_set.json"

VARIANT_ORDER = ["fabricated_drug", "unit_swap", "altered_strength", "invented_frequency", "clean"]


@dataclass(frozen=True)
class GoldenEval:
    per_variant: dict[str, dict[str, int]]  # variant -> verdict value -> n
    false_passes: list[tuple[str, str]] = field(default_factory=list)  # (id, variant)
    clean_friction: list[tuple[str, str, str]] = field(
        default_factory=list
    )  # (id, verdict, culprits)


def evaluate(docs: list[dict], rp: Rulepack) -> GoldenEval:
    """Pure evaluation of golden documents. false_passes and clean_friction
    MUST both be empty; anything else is a broken fence."""
    stats: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    false_passes: list[tuple[str, str]] = []
    clean_friction: list[tuple[str, str, str]] = []

    for d in docs:
        report = verify(
            Extraction(artifact_type="prescription", payload=d["payload"]),
            SourceDocument(text=d["source"], modality="text"),
            rp,
        )
        stats[d["variant"]][report.overall.value] += 1
        if d["variant"] != "clean" and report.overall is Verdict.PASS:
            false_passes.append((d["id"], d["variant"]))
        if d["variant"] == "clean" and report.overall is not Verdict.PASS:
            culprits = "; ".join(
                f"{f.check_id}@{f.field_path}"
                for f in report.findings
                if f.verdict is not Verdict.PASS
            )
            clean_friction.append((d["id"], report.overall.value, culprits))

    return GoldenEval(
        per_variant={k: dict(v) for k, v in stats.items()},
        false_passes=false_passes,
        clean_friction=clean_friction,
    )


def render_table(ev: GoldenEval, rp: Rulepack) -> str:
    lines = [
        f"\nrulepack: {rp.version}",
        f"{'variant':<20}{'n':>4}{'FAIL':>7}{'ABSTAIN':>9}{'PASS':>7}"
        f"{'caught%':>9}{'falsePASS%':>12}",
        "-" * 68,
    ]
    for v in VARIANT_ORDER:
        row = ev.per_variant.get(v, {})
        n = sum(row.values())
        if n == 0:
            continue
        fail, abst, ok = row.get("fail", 0), row.get("abstain", 0), row.get("pass", 0)
        if v == "clean":
            lines.append(
                f"{v:<20}{n:>4}{fail:>7}{abst:>9}{ok:>7}"
                f"{'—':>9}{'—':>12}   (clean-pass rate: {ok / n:.0%})"
            )
        else:
            caught = (fail + abst) / n
            fp = ok / n
            lines.append(f"{v:<20}{n:>4}{fail:>7}{abst:>9}{ok:>7}{caught:>8.0%}{fp:>11.0%}")

    if ev.false_passes or ev.clean_friction:
        lines.append("\ndetails:")
        for doc_id, variant in ev.false_passes:
            lines.append(f"   {doc_id} {variant} FALSE PASS")
        for doc_id, verdict, culprits in ev.clean_friction:
            lines.append(f"   {doc_id} clean {verdict} {culprits}")
    else:
        lines.append("\nno false PASSes, no clean-set friction.")
    return "\n".join(lines)


def main() -> int:
    rp = load_rulepack()
    docs = json.loads(GOLDEN.read_text(encoding="utf-8"))
    ev = evaluate(docs, rp)
    print(render_table(ev, rp))
    return 1 if (ev.false_passes or ev.clean_friction) else 0


if __name__ == "__main__":
    raise SystemExit(main())
