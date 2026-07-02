import pytest

from medfence.normalize import (
    best_window_match,
    find_numbers_with_units,
    levenshtein,
    norm_number,
    norm_text,
    norm_unit,
    similarity,
    try_norm_number,
)

# ---------------- norm_text ----------------


def test_norm_text_basics():
    assert norm_text("  Tab   Paracetamol\t500 MG ") == "tab paracetamol 500 mg"


def test_norm_text_nfkc_folds_micro_sign():
    # U+00B5 MICRO SIGN NFKC-folds to U+03BC GREEK SMALL LETTER MU
    assert norm_text("µg") == norm_text("μg")


# ---------------- norm_unit ----------------


@pytest.mark.parametrize(
    ("raw", "canon"),
    [
        ("mg", "mg"),
        ("MG", "mg"),
        ("Mgs", "mg"),
        ("milligrams", "mg"),
        ("mcg", "mcg"),
        ("ug", "mcg"),
        ("µg", "mcg"),
        ("μg", "mcg"),
        ("g", "g"),
        ("gm", "g"),
        ("ml", "ml"),
        ("IU", "iu"),
        ("units", "iu"),
        ("%", "%"),
    ],
)
def test_norm_unit_aliases(raw, canon):
    assert norm_unit(raw) == canon


def test_norm_unit_unknown_is_none():
    assert norm_unit("floz") is None
    assert norm_unit("") is None


def test_mg_and_mcg_never_merge():
    assert norm_unit("mg") != norm_unit("mcg")
    assert norm_unit("milligram") != norm_unit("microgram")


# ---------------- numbers ----------------


@pytest.mark.parametrize(
    ("raw", "canon"),
    [
        (500, "500"),
        ("500", "500"),
        (500.0, "500"),
        (62.5, "62.5"),
        (0.5, "0.5"),
        ("0.50", "0.5"),
        (5e-05, "0.00005"),  # decimal notation, never scientific
        (60000, "60000"),
    ],
)
def test_try_norm_number_canonical(raw, canon):
    assert try_norm_number(raw) == canon


@pytest.mark.parametrize(
    "junk",
    [
        True,
        False,
        None,
        "half",
        "",
        "1,000",
        [500],
        {"v": 5},
        float("nan"),
        float("inf"),
        float("-inf"),
        "nan",
        "inf",
    ],
)
def test_try_norm_number_rejects_junk(junk):
    assert try_norm_number(junk) is None


def test_norm_number_raises_on_junk():
    with pytest.raises(ValueError):
        norm_number("half")


# ---------------- levenshtein / similarity ----------------


def test_levenshtein_known_distances():
    assert levenshtein("", "") == 0
    assert levenshtein("abc", "") == 3
    assert levenshtein("kitten", "sitting") == 3
    assert levenshtein("paracetamol", "paracetamol") == 0


def test_levenshtein_symmetry():
    assert levenshtein("dolo", "dol") == levenshtein("dol", "dolo")


def test_similarity_bounds():
    assert similarity("paracetamol", "paracetamol") == 1.0
    assert similarity("", "") == 1.0
    assert 0.0 <= similarity("xyz", "paracetamol") <= 1.0


# ---------------- find_numbers_with_units ----------------


def test_find_numbers_basic():
    hits = find_numbers_with_units("Tab Paracetamol 500 mg BD")
    assert [(h["number"], h["unit"]) for h in hits] == [("500", "mg")]


def test_find_numbers_attached_unit():
    hits = find_numbers_with_units("500mg")
    assert hits[0]["unit"] == "mg"


def test_find_numbers_non_unit_token_excluded_from_span():
    text = "Tab Amlodipine 10 mg OD x 5 days"
    hits = {h["number"]: h for h in find_numbers_with_units(text)}
    # "5" is followed by "days", which is not a unit: span must end at the digit.
    a, b = hits["5"]["span"]
    assert text[a:b] == "5"
    assert hits["5"]["unit"] is None
    a, b = hits["10"]["span"]
    assert text[a:b] == "10 mg"


@pytest.mark.parametrize("mu", ["µ", "μ"])
def test_find_numbers_microgram_both_codepoints(mu):
    hits = find_numbers_with_units(f"Tab Eltroxin 50 {mu}g OD")
    assert ("50", "mcg") in {(h["number"], h["unit"]) for h in hits}


def test_find_numbers_dose_pattern_has_no_units():
    hits = find_numbers_with_units("1-0-1")
    assert [(h["number"], h["unit"]) for h in hits] == [("1", None), ("0", None), ("1", None)]


# ---------------- best_window_match ----------------


def test_best_window_exact_hit():
    sim, _span, matched = best_window_match("Paracetamol", "Tab Paracetamol 500 mg")
    assert sim == 1.0
    assert matched == "Paracetamol"


def test_best_window_tie_breaks_to_earliest():
    text = "para x para"
    _, span, _ = best_window_match("para", text)
    assert span == (0, 4)


def test_best_window_empty_inputs():
    assert best_window_match("", "some text") == (0.0, (0, 0), "")
    assert best_window_match("needle", "") == (0.0, (0, 0), "")
