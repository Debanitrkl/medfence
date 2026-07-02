"""Family G — span grounding ("no span, no claim").

Catches fabrication and alteration: values in the payload that do not faithfully
appear in the source. Numbers and units are exact-after-normalization; names are
fuzzy with rulepack thresholds.
"""

from __future__ import annotations

from typing import Any

from ..contract import Evidence, Finding, Severity, SourceDocument, Verdict
from ..normalize import (
    best_window_match,
    find_numbers_with_units,
    norm_text,
    norm_unit,
    try_norm_number,
)
from ..rulepack import Rulepack

# Closed grammar of Indian prescription frequency shorthand (Family R uses it too).
FREQUENCY_VOCAB = {
    "od",
    "bd",
    "bid",
    "td",
    "tds",
    "tid",
    "qid",
    "hs",
    "sos",
    "stat",
    "q4h",
    "q6h",
    "q8h",
    "q12h",
    "od hs",
    "before food",
    "after food",
    "empty stomach",
    "weekly",
    "once weekly",
    "alternate days",
}


def _dose_pattern_ok(tok: str) -> bool:
    """Patterns like 1-0-1, 1-1-1, 1/2-0-1/2."""
    parts = tok.split("-")
    if len(parts) not in (2, 3):
        return False
    return all(p in {"0", "1", "2", "1/2", "1.5"} for p in parts)


def frequency_in_grammar(freq: str) -> bool:
    t = norm_text(freq)
    return t in FREQUENCY_VOCAB or _dose_pattern_ok(t)


def _line_window(text: str, span: tuple[int, int]) -> tuple[int, int]:
    """Char range of the full line(s) containing span. Prescriptions are
    line-oriented; a medication's strength/frequency must ground on ITS line,
    not anywhere in the document (prevents cross-medication span collisions)."""
    start = text.rfind("\n", 0, span[0]) + 1
    end = text.find("\n", span[1])
    if end == -1:
        end = len(text)
    return (start, end)


def check_grounding(
    source: SourceDocument, meds: list[dict[str, Any]], rp: Rulepack
) -> list[Finding]:
    findings: list[Finding] = []

    low_ocr = source.ocr_confidence is not None and source.ocr_confidence < rp.ocr_confidence_floor

    for i, med in enumerate(meds):
        base = f"$.medications[{i}]"
        grounded_any = False
        window: tuple[int, int] | None = None  # set if/when the name grounds

        # --- name grounding (fuzzy, thresholds from rulepack) ---
        name = str(med.get("name") or "")
        if name:
            path = f"{base}.name"
            if low_ocr:
                findings.append(
                    Finding(
                        "grounding.span_match",
                        path,
                        Verdict.ABSTAIN,
                        Severity.CRITICAL,
                        Evidence(kind="rule", rule_id="ocr_confidence_floor"),
                        "source OCR confidence below floor; cannot ground name",
                    )
                )
            else:
                sim, span, matched = best_window_match(name, source.text)
                ev = Evidence(
                    kind="source_span",
                    source_span=span,
                    matched_text=matched,
                    similarity=round(sim, 4),
                )
                if sim >= rp.name_fuzzy_pass:
                    findings.append(
                        Finding("grounding.span_match", path, Verdict.PASS, Severity.CRITICAL, ev)
                    )
                    grounded_any = True
                    window = _line_window(source.text, span)
                elif sim >= rp.name_fuzzy_abstain:
                    findings.append(
                        Finding(
                            "grounding.span_match",
                            path,
                            Verdict.ABSTAIN,
                            Severity.CRITICAL,
                            ev,
                            "name only weakly matches source; human review",
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            "grounding.span_match",
                            path,
                            Verdict.FAIL,
                            Severity.CRITICAL,
                            ev,
                            "extracted name not found in source",
                        )
                    )

        # --- strength grounding: exact-after-normalization number + unit adjacency ---
        strength = med.get("strength")
        if not isinstance(strength, dict):
            strength = {}
        val, unit = strength.get("value"), strength.get("unit")
        if val is not None and unit:
            path = f"{base}.strength"
            want_num = try_norm_number(val)
            want_unit = norm_unit(str(unit))
            if want_num is None:
                findings.append(
                    Finding(
                        "grounding.span_match",
                        path,
                        Verdict.ABSTAIN,
                        Severity.CRITICAL,
                        Evidence(kind="rule", rule_id="unparseable_value"),
                        f"strength value {val!r} is not a finite number; cannot ground",
                    )
                )
            elif want_unit is None:
                findings.append(
                    Finding(
                        "grounding.unit_integrity",
                        path,
                        Verdict.FAIL,
                        Severity.CRITICAL,
                        Evidence(kind="rule", rule_id="unknown_unit"),
                        f"unit '{unit}' is not a recognized dosage unit",
                    )
                )
            elif low_ocr:
                findings.append(
                    Finding(
                        "grounding.span_match",
                        path,
                        Verdict.ABSTAIN,
                        Severity.CRITICAL,
                        Evidence(kind="rule", rule_id="ocr_confidence_floor"),
                        "source OCR confidence below floor; cannot ground strength",
                    )
                )
            elif window is None:
                # Name never grounded -> no local anchor. Searching the whole
                # document invites cross-medication collisions, so ABSTAIN.
                findings.append(
                    Finding(
                        "grounding.span_match",
                        path,
                        Verdict.ABSTAIN,
                        Severity.CRITICAL,
                        Evidence(kind="rule", rule_id="cannot_localize"),
                        "medication name did not ground; strength cannot be localized",
                    )
                )
            else:
                w0, w1 = window
                local = find_numbers_with_units(source.text[w0:w1])
                num_hits = [h for h in local if h["number"] == want_num]
                exact = [h for h in num_hits if h["unit"] == want_unit]
                if exact:
                    h = exact[0]
                    span_abs = (h["span"][0] + w0, h["span"][1] + w0)
                    findings.append(
                        Finding(
                            "grounding.span_match",
                            path,
                            Verdict.PASS,
                            Severity.CRITICAL,
                            Evidence(
                                kind="source_span",
                                source_span=span_abs,
                                matched_text=source.text[span_abs[0] : span_abs[1]],
                                similarity=1.0,
                            ),
                        )
                    )
                    grounded_any = True
                elif num_hits:
                    h = num_hits[0]
                    span_abs = (h["span"][0] + w0, h["span"][1] + w0)
                    findings.append(
                        Finding(
                            "grounding.unit_integrity",
                            path,
                            Verdict.FAIL,
                            Severity.CRITICAL,
                            Evidence(
                                kind="source_span",
                                source_span=span_abs,
                                matched_text=source.text[span_abs[0] : span_abs[1]],
                            ),
                            f"number {want_num} found on medication's line but with unit "
                            f"'{h['unit']}' — extracted unit '{want_unit}' contradicts source",
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            "grounding.span_match",
                            path,
                            Verdict.FAIL,
                            Severity.CRITICAL,
                            Evidence(kind="rule", rule_id="number_not_in_source"),
                            f"strength {want_num}{want_unit} does not appear on this "
                            f"medication's line in the source",
                        )
                    )

        # --- frequency grounding: token must appear on this medication's line ---
        freq = med.get("frequency")
        if freq:
            path = f"{base}.frequency"
            if window is None:
                findings.append(
                    Finding(
                        "grounding.span_match",
                        path,
                        Verdict.ABSTAIN,
                        Severity.MAJOR,
                        Evidence(kind="rule", rule_id="cannot_localize"),
                        "medication name did not ground; frequency cannot be localized",
                    )
                )
            else:
                w0, w1 = window
                sim, span, matched = best_window_match(str(freq), source.text[w0:w1])
                span_abs = (span[0] + w0, span[1] + w0)
                ev = Evidence(
                    kind="source_span",
                    source_span=span_abs,
                    matched_text=matched,
                    similarity=round(sim, 4),
                )
                if sim >= rp.name_fuzzy_pass:
                    findings.append(
                        Finding("grounding.span_match", path, Verdict.PASS, Severity.MAJOR, ev)
                    )
                    grounded_any = True
                else:
                    findings.append(
                        Finding(
                            "grounding.span_match",
                            path,
                            Verdict.FAIL,
                            Severity.MAJOR,
                            ev,
                            "extracted frequency not found on this medication's line",
                        )
                    )

        # --- orphan detection: fully ungrounded medication object ---
        if not grounded_any:
            med_grounding = [
                f
                for f in findings
                if (f.field_path == base or f.field_path.startswith(base + "."))
                and f.check_id.startswith("grounding.")
            ]
            all_abstain = med_grounding and all(f.verdict is Verdict.ABSTAIN for f in med_grounding)
            if all_abstain:
                # Nothing was decidable (e.g., low OCR). Couldn't-check is not
                # contradicted: ABSTAIN, still fail-closed (routes to human).
                findings.append(
                    Finding(
                        "grounding.no_orphans",
                        base,
                        Verdict.ABSTAIN,
                        Severity.CRITICAL,
                        Evidence(kind="rule", rule_id="undecidable"),
                        "no field of this medication could be grounded (undecidable "
                        "source); human review required",
                    )
                )
            else:
                findings.append(
                    Finding(
                        "grounding.no_orphans",
                        base,
                        Verdict.FAIL,
                        Severity.CRITICAL,
                        Evidence(kind="rule", rule_id="no_grounded_field"),
                        "no field of this medication grounds anywhere in the source "
                        "(possible fabrication)",
                    )
                )

    return findings
