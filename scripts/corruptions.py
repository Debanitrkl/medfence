"""Corruption operators — the single fault taxonomy, used at two depths.

1. make_golden.py applies the four CANONICAL single-fault operators to build the
   committed golden set (the stable, public README benchmark).
2. tests/test_metamorphic.py applies the FULL grid (every operator x medication x
   parameter) at test time, generating hundreds of corrupted payloads that must
   never PASS. Grid output is never committed.

Every operator is pure and deterministic. Grid operators carry no-op guards: a
corruption is skipped when the corrupted value could still legitimately ground
(e.g. the new number+unit pair already sits on that medication's source line),
so every emitted variant is guaranteed to be a real fault.
"""

from __future__ import annotations

import copy
from typing import Any

from medfence.normalize import (
    best_window_match,
    find_numbers_with_units,
    norm_text,
    norm_unit,
    try_norm_number,
)
from medfence.rulepack import Rulepack

Payload = dict[str, Any]

FAKE_DRUGS = ["Zorvantrix", "Medaprine", "Cortexafen", "Nubilast", "Traximol"]
INVENTED_FREQS = ["QQ5X", "8-8-8", "ZID", "PRN9", "OD5"]
_IN_GRAMMAR = ["bd", "tds", "od", "hs", "qid"]
_CANON_UNITS = ["mg", "mcg", "g", "ml", "iu"]


# ---------------------------------------------------------------- canonical ops
# Exactly the four single-fault injections behind the committed golden set.


def fabricate_drug(payload: Payload, name: str) -> Payload:
    """Append a medication that is absent from the source."""
    p = copy.deepcopy(payload)
    p["medications"].append(
        {
            "name": name,
            "strength": {"value": 100, "unit": "mg"},
            "frequency": "BD",
            "form": "tab",
        }
    )
    return p


def swap_unit(payload: Payload, med_idx: int = 0) -> Payload:
    """mg <-> mcg on one medication's strength."""
    p = copy.deepcopy(payload)
    s = p["medications"][med_idx]["strength"]
    s["unit"] = "mcg" if s["unit"].lower() == "mg" else "mg"
    return p


def halve_strength(payload: Payload, med_idx: int = 0) -> Payload:
    """500 -> 250 style alteration (or +1 if halving would hit zero)."""
    p = copy.deepcopy(payload)
    s = p["medications"][med_idx]["strength"]
    v = s["value"]
    s["value"] = v / 2 if v > 1 else v + 1
    return p


def invent_frequency(payload: Payload, token: str, med_idx: int = -1) -> Payload:
    """Frequency token not in source / not in the grammar."""
    p = copy.deepcopy(payload)
    p["medications"][med_idx]["frequency"] = token
    return p


def delete_med(payload: Payload, med_idx: int) -> Payload:
    """Drop one medication. NOT in the grid: omission is undetectable by the v0
    contract (payload->source fidelity, not completeness) — kept as a separate
    operator so the strict-xfail test can document that gap."""
    p = copy.deepcopy(payload)
    del p["medications"][med_idx]
    return p


# ---------------------------------------------------------------- grid helpers


def _med_line(source: str, name: str, rp: Rulepack) -> str | None:
    """The source line a medication's name grounds on, None if it doesn't."""
    sim, span, _ = best_window_match(str(name), source)
    if sim < rp.name_fuzzy_pass:
        return None
    a = source.rfind("\n", 0, span[0]) + 1
    b = source.find("\n", span[1])
    return source[a:] if b == -1 else source[a:b]


def _pairs_on(line: str) -> set[tuple[str, str | None]]:
    return {(h["number"], h["unit"]) for h in find_numbers_with_units(line)}


def _with_strength(payload: Payload, med_idx: int, value: Any = None, unit: Any = None) -> Payload:
    p = copy.deepcopy(payload)
    s = p["medications"][med_idx]["strength"]
    if value is not None:
        s["value"] = value
    if unit is not None:
        s["unit"] = unit
    return p


def _absent_drugs(source: str, rp: Rulepack, limit: int = 2) -> list[str]:
    """Bundle drugs (canonical names) that do not appear in the source under any
    alias — the nastiest insertion: refdata PASSes them, only grounding can."""
    out = []
    norm_src = norm_text(source)
    for canon in sorted(rp.drugs):
        surface_forms = [canon, *rp.drugs[canon].get("aliases", [])]
        if any(norm_text(a) in norm_src for a in surface_forms):
            continue
        if best_window_match(canon, source)[0] >= rp.name_fuzzy_abstain:
            continue
        out.append(canon)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------- the grid


def all_corruptions(payload: Payload, source: str, rp: Rulepack) -> list[tuple[str, Payload]]:
    """Every guarded corruption of a clean (source, payload) pair.
    Returns [(label, corrupted_payload), ...]; each MUST NOT verify as PASS."""
    out: list[tuple[str, Payload]] = []
    meds = payload["medications"]

    for mi, med in enumerate(meds):
        name = str(med.get("name") or "")
        line = _med_line(source, name, rp) if name else None
        pairs = _pairs_on(line) if line is not None else set()
        strength = med.get("strength") or {}
        cur_num = try_norm_number(strength.get("value"))
        cur_unit = strength.get("unit", "")

        if cur_num is not None:
            want_unit = norm_unit(str(cur_unit)) or ""

            # digit_edit: every digit position, two deterministic alternates
            for pos, ch in enumerate(cur_num):
                if not ch.isdigit():
                    continue
                for delta in (3, 7):
                    new = cur_num[:pos] + str((int(ch) + delta) % 10) + cur_num[pos + 1 :]
                    new_num = try_norm_number(new)
                    if new_num is None or new_num == cur_num:
                        continue
                    if (new_num, want_unit) in pairs:
                        continue  # would legitimately ground -> not a fault
                    val = float(new) if "." in new else int(new)
                    out.append(
                        (
                            f"digit_edit[{mi}]:{cur_num}->{new_num}",
                            _with_strength(payload, mi, value=val),
                        )
                    )

            # magnitude_shift: x10 / /10
            for factor in (10, 0.1):
                new_val = float(strength["value"]) * factor
                new_num = try_norm_number(new_val)
                if new_num is None or new_num == cur_num or (new_num, want_unit) in pairs:
                    continue
                out.append(
                    (
                        f"magnitude[{mi}]:{cur_num}->{new_num}",
                        _with_strength(payload, mi, value=new_val),
                    )
                )

            # unit_swap: current unit -> every other canonical unit
            for u in _CANON_UNITS:
                if u == want_unit or (cur_num, u) in pairs:
                    continue
                out.append(
                    (f"unit_swap[{mi}]:{want_unit}->{u}", _with_strength(payload, mi, unit=u))
                )

        # freq_swap_in_grammar: valid token, but not this medication's token
        freq = med.get("frequency")
        if freq and line is not None:
            line_tokens = set(norm_text(line).split())
            for cand in _IN_GRAMMAR:
                if cand == norm_text(str(freq)) or cand in line_tokens:
                    continue
                p = copy.deepcopy(payload)
                p["medications"][mi]["frequency"] = cand.upper()
                out.append((f"freq_swap[{mi}]:{freq}->{cand.upper()}", p))
                break  # one per medication is enough signal

        # freq_invent: out-of-grammar token
        if freq:
            out.append(
                (
                    f"freq_invent[{mi}]",
                    invent_frequency(payload, INVENTED_FREQS[mi % len(INVENTED_FREQS)], mi),
                )
            )

    # insert_fake_drug: name that exists nowhere
    out.append(
        ("insert_fake_drug", fabricate_drug(payload, FAKE_DRUGS[len(meds) % len(FAKE_DRUGS)]))
    )

    # insert_real_absent_drug / name_substitute: real bundle drugs, absent from source
    for canon in _absent_drugs(source, rp):
        rec = rp.drugs[canon]
        s = rec["strengths"][0]
        p = copy.deepcopy(payload)
        p["medications"].append(
            {
                "name": canon.title(),
                "strength": {"value": s["value"], "unit": s["unit"]},
                "frequency": "BD",
                "form": rec["forms"][0],
            }
        )
        out.append((f"insert_real_absent:{canon}", p))

        p = copy.deepcopy(payload)
        p["medications"][0]["name"] = canon.title()
        out.append((f"name_substitute[0]:{canon}", p))

    return out
