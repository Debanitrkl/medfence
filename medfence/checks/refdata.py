"""Family R — reference validity.

Extracted values must exist in the pinned reference bundle. Fuzzy lookup is
allowed for retrieval, but a weak hit is ABSTAIN, never PASS. Missing refdata
is ABSTAIN, never PASS (invariant 5). dose_in_range is a MARKETED-STRENGTH
check, deliberately not a clinical dosing judgment (ADR-001 SaMD line).
"""

from __future__ import annotations

from typing import Any

from ..contract import Evidence, Finding, Severity, Verdict
from ..normalize import norm_text, norm_unit, similarity, try_norm_number
from ..rulepack import Rulepack
from .grounding import frequency_in_grammar


def _lookup_drug(name: str, rp: Rulepack) -> tuple[str | None, float, str | None]:
    """Return (canonical_name, similarity, matched_alias). Deterministic:
    exact alias hit first, else best fuzzy over aliases, ties by lexicographic alias."""
    t = norm_text(name)
    if t in rp.aliases:
        return rp.aliases[t], 1.0, t
    best: tuple[str | None, float, str | None] = (None, 0.0, None)
    for alias in sorted(rp.aliases):
        sim = similarity(t, alias)
        if sim > best[1]:
            best = (rp.aliases[alias], sim, alias)
    return best


def check_refdata(meds: list[dict[str, Any]], rp: Rulepack) -> list[Finding]:
    findings: list[Finding] = []

    for i, med in enumerate(meds):
        base = f"$.medications[{i}]"
        name = str(med.get("name") or "")
        canon, sim, alias = _lookup_drug(name, rp) if name else (None, 0.0, None)

        # --- drug_exists ---
        if name:
            path = f"{base}.name"
            if canon and sim >= rp.refdata_fuzzy_pass:
                findings.append(
                    Finding(
                        "refdata.drug_exists",
                        path,
                        Verdict.PASS,
                        Severity.MAJOR,
                        Evidence(
                            kind="refdata_entry",
                            refdata_key=canon,
                            matched_text=alias,
                            similarity=round(sim, 4),
                        ),
                    )
                )
            else:
                # Cannot distinguish "not a real drug" from "not in our incomplete
                # bundle" -> ABSTAIN. Fabricated drugs are FAILed by grounding.
                # Invariant 3: when no bundle entry matched at all, the evidence
                # must fall back to a rule id — never an empty refdata_entry.
                ev = (
                    Evidence(
                        kind="refdata_entry",
                        refdata_key=canon,
                        matched_text=alias,
                        similarity=round(sim, 4),
                    )
                    if canon is not None
                    else Evidence(kind="rule", rule_id="no_refdata_match", similarity=round(sim, 4))
                )
                findings.append(
                    Finding(
                        "refdata.drug_exists",
                        path,
                        Verdict.ABSTAIN,
                        Severity.MAJOR,
                        ev,
                        "no confident match in reference bundle",
                    )
                )

        rec = rp.drugs.get(canon) if (canon and sim >= rp.refdata_fuzzy_pass) else None

        # --- dose_in_range (marketed strengths only) ---
        strength = med.get("strength")
        if not isinstance(strength, dict):
            strength = {}
        val, unit = strength.get("value"), strength.get("unit")
        if val is not None and unit:
            path = f"{base}.strength"
            want_num = try_norm_number(val)
            if rec is None:
                findings.append(
                    Finding(
                        "refdata.dose_in_range",
                        path,
                        Verdict.ABSTAIN,
                        Severity.MAJOR,
                        Evidence(kind="rule", rule_id="drug_unresolved"),
                        "cannot check strength: drug not resolved in bundle",
                    )
                )
            elif want_num is None:
                findings.append(
                    Finding(
                        "refdata.dose_in_range",
                        path,
                        Verdict.ABSTAIN,
                        Severity.MAJOR,
                        Evidence(kind="rule", rule_id="unparseable_value"),
                        f"strength value {val!r} is not a finite number; cannot check",
                    )
                )
            else:
                want = (want_num, norm_unit(str(unit)))
                # Bundle units are normalized too, so a future "IU"/"Mg" entry
                # cannot silently break matching.
                marketed = {
                    (try_norm_number(s["value"]), norm_unit(str(s["unit"])))
                    for s in rec["strengths"]
                }
                if want in marketed:
                    findings.append(
                        Finding(
                            "refdata.dose_in_range",
                            path,
                            Verdict.PASS,
                            Severity.MAJOR,
                            Evidence(
                                kind="refdata_entry",
                                refdata_key=canon,
                                matched_text=f"{want[0]}{want[1]}",
                            ),
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            "refdata.dose_in_range",
                            path,
                            Verdict.FAIL,
                            Severity.MAJOR,
                            Evidence(kind="refdata_entry", refdata_key=canon),
                            f"{want[0]}{want[1]} is not a marketed strength of {canon} "
                            f"in bundle {rp.version}",
                        )
                    )

        # --- dose_form_valid ---
        form = med.get("form")
        if form:
            path = f"{base}.form"
            if rec is None:
                findings.append(
                    Finding(
                        "refdata.dose_form_valid",
                        path,
                        Verdict.ABSTAIN,
                        Severity.MINOR,
                        Evidence(kind="rule", rule_id="drug_unresolved"),
                    )
                )
            elif norm_text(str(form)) in {norm_text(f) for f in rec["forms"]}:
                findings.append(
                    Finding(
                        "refdata.dose_form_valid",
                        path,
                        Verdict.PASS,
                        Severity.MINOR,
                        Evidence(kind="refdata_entry", refdata_key=canon),
                    )
                )
            else:
                findings.append(
                    Finding(
                        "refdata.dose_form_valid",
                        path,
                        Verdict.FAIL,
                        Severity.MINOR,
                        Evidence(kind="refdata_entry", refdata_key=canon),
                        f"form '{form}' not a known form of {canon}",
                    )
                )

        # --- frequency_vocab (closed grammar) ---
        freq = med.get("frequency")
        if freq:
            path = f"{base}.frequency"
            if frequency_in_grammar(str(freq)):
                findings.append(
                    Finding(
                        "refdata.frequency_vocab",
                        path,
                        Verdict.PASS,
                        Severity.MAJOR,
                        Evidence(kind="rule", rule_id="frequency_grammar"),
                    )
                )
            else:
                findings.append(
                    Finding(
                        "refdata.frequency_vocab",
                        path,
                        Verdict.FAIL,
                        Severity.MAJOR,
                        Evidence(kind="rule", rule_id="frequency_grammar"),
                        f"'{freq}' does not parse in the Indian prescription frequency grammar",
                    )
                )

    return findings
