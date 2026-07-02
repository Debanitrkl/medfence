"""Shared Hypothesis strategies.

clean_cases() builds (source, payload) pairs that are consistent BY CONSTRUCTION
from the pinned reference bundle — the generative twin of the golden set's clean
documents. junk_payloads exercises the schema boundary of verify().
"""

from __future__ import annotations

from hypothesis import strategies as st

from medfence import load_rulepack

RP = load_rulepack()

json_scalars = (
    st.none()
    | st.booleans()
    | st.integers(-(10**6), 10**6)
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(max_size=40)
)
json_values = st.recursive(
    json_scalars,
    lambda kids: (
        st.lists(kids, max_size=4) | st.dictionaries(st.text(max_size=10), kids, max_size=4)
    ),
    max_leaves=25,
)

# Arbitrary near-JSON payloads: the fence must never crash and never PASS junk.
junk_payloads = st.dictionaries(
    st.text(max_size=12), json_values, max_size=5
) | st.fixed_dictionaries({"medications": st.lists(json_values, max_size=4)})

source_texts = st.text(max_size=200)

_FREQS = ["od", "bd", "tds", "hs", "sos", "1-0-1"]

# Names with digits (e.g. "vitamin d3") are excluded: the digit would collide
# with number grounding in a synthetic one-line construction.
_NAMES = sorted(n for n in RP.drugs if not any(c.isdigit() for c in n))


@st.composite
def clean_cases(draw) -> tuple[str, dict]:
    picks = draw(st.lists(st.sampled_from(_NAMES), min_size=1, max_size=4, unique=True))
    lines, meds = ["Rx"], []
    for canon in picks:
        rec = RP.drugs[canon]
        s = draw(st.sampled_from(rec["strengths"]))
        freq = draw(st.sampled_from(_FREQS))
        form = rec["forms"][0]
        lines.append(f"{form.title()} {canon.title()} {s['value']} {s['unit']} {freq.upper()}")
        meds.append(
            {
                "name": canon.title(),
                "strength": {"value": s["value"], "unit": s["unit"]},
                "frequency": freq,
                "form": form,
            }
        )
    return "\n".join(lines), {"medications": meds}
