# ADR-001: v0 Verification Contract for Clinical LLM Outputs

**Status:** Proposed
**Date:** 2026-07-02
**Deciders:** Deba (solo maintainer)
**Working name:** `medfence` (placeholder)

## Context

LLM-based extraction is entering clinical workflows (scribes, prescription digitization,
lab-report parsing, discharge summarization) faster than verification infrastructure is
being built. Known failure modes include fabricated medications, inserted phrases in
speech-to-text, silently altered dosages, and plausible-but-wrong codes. Point-detection
AI is commoditizing; the durable, abstractable layer is the deterministic trust boundary
between model output and clinical action.

Design forces:

- **Fail-closed is non-negotiable.** In this domain, a false PASS is categorically worse
  than a false FAIL. The contract must make "unverifiable" a first-class outcome, not an
  edge case.
- **Determinism is the product.** Same input + same rulepack version + same reference-data
  snapshot must produce byte-identical verdicts. No network calls, no model calls, no
  clock-dependence inside the verification path. This is what makes verdicts auditable
  and the library trustworthy in a way another LLM-as-judge never can be.
- **Regulatory posture shapes scope.** A tool that verifies *fidelity* (does the output
  faithfully represent the source?) and *referential validity* (is this a real drug, a
  valid code, a plausible unit?) is infrastructure. A tool that judges *clinical
  appropriateness* (is this prescription safe for this patient?) starts to look like a
  medical device (SaMD). v0 stays firmly on the infrastructure side.
- **Solo dev, weekend v0, Indian artifacts first.** One artifact type end-to-end beats
  four artifact types half-done.

## Decision

Build v0 as a pure-function Python library exposing a single entrypoint:

```
verify(extraction, source, rulepack) -> VerificationReport
```

with three hard guarantees: (1) deterministic, (2) fail-closed, (3) every verdict carries
machine-checkable evidence. v0 covers **one artifact type — the outpatient prescription**
— with two check families: **span grounding** and **reference validity**. The library
flags; it never auto-corrects.

## The Contract

### Inputs

```python
@dataclass(frozen=True)
class SourceDocument:
    text: str                    # OCR/STT output or raw text of the source artifact
    modality: str                # "ocr" | "stt" | "text"
    ocr_confidence: float | None # optional, gates ABSTAIN behavior

@dataclass(frozen=True)
class Extraction:
    artifact_type: str           # "prescription" (v0), later "lab_report", "discharge_summary"
    payload: dict                # the LLM's structured output, schema-validated first
    extractor_meta: dict         # model id, prompt hash — recorded, never used in logic

@dataclass(frozen=True)
class Rulepack:
    version: str                 # semver; pinned in every report
    checks: tuple[CheckSpec, ...]
    refdata_snapshot: str        # content hash of the reference-data bundle
```

### Output

```python
class Verdict(Enum):
    PASS = "pass"          # all applicable checks passed with evidence
    FAIL = "fail"          # at least one check found a contradiction
    ABSTAIN = "abstain"    # could not verify (missing refdata, low OCR confidence,
                           # unmatchable span). Fail-closed: ABSTAIN routes to a human,
                           # same as FAIL, but is distinguished for analytics.

@dataclass(frozen=True)
class Finding:
    check_id: str                # e.g. "grounding.span_match", "refdata.drug_exists"
    field_path: str              # JSONPath into extraction.payload, e.g. "$.medications[2].dose"
    verdict: Verdict
    severity: str                # "critical" | "major" | "minor"
    evidence: Evidence           # ALWAYS present; a finding without evidence is invalid

@dataclass(frozen=True)
class Evidence:
    kind: str                    # "source_span" | "refdata_entry" | "rule"
    source_span: tuple[int, int] | None   # char offsets into SourceDocument.text
    matched_text: str | None
    refdata_key: str | None      # e.g. formulary row id
    rule_id: str | None
    similarity: float | None     # for fuzzy span matches

@dataclass(frozen=True)
class VerificationReport:
    overall: Verdict             # worst-of over critical/major findings; fail-closed
    findings: tuple[Finding, ...]
    coverage: float              # fraction of payload fields that had ≥1 applicable check
    rulepack_version: str
    refdata_snapshot: str
    input_hashes: dict           # sha256 of source.text and canonicalized payload
```

**Aggregation rule (fail-closed):** `overall = FAIL` if any critical/major finding FAILs;
`ABSTAIN` if none fail but any critical field ABSTAINs or `coverage < threshold`;
`PASS` only when every critical field passes with evidence. Minor findings never
upgrade a PASS to FAIL but always appear in the report.

**Coverage is a first-class output.** A report that passed 3 checks on a 40-field payload
is nearly meaningless; consumers must be able to see how much of the extraction was
actually verified. Silent non-coverage is the failure mode of every naive validator.

### Invariants (the actual "contract")

1. `verify()` performs no I/O. Reference data is loaded ahead of time as an immutable,
   content-hashed bundle.
2. Identical `(source, extraction, rulepack)` → identical `VerificationReport`, bit for bit.
3. No finding without evidence. If a check cannot produce evidence, it must ABSTAIN.
4. The library never mutates or "corrects" the extraction. Flag, don't fix.
5. Unknown artifact types, unknown fields, or missing refdata → ABSTAIN, never PASS.
6. `extractor_meta` is recorded for audit but must never influence any verdict
   (no "trust this model more" logic — that would smuggle probabilism back in).

## Check Families

### v0 — in scope

**Family G: Span grounding ("no span, no claim")**
Every extracted atomic value must align to a span in the source text.

- `grounding.span_match` — exact or fuzzy match (normalized edit distance) of the
  extracted value against the source; threshold configurable per field type in the
  rulepack. Numbers and units use exact-after-normalization matching only — fuzzy
  matching a dosage number is how you approve a hallucination.
- `grounding.unit_integrity` — the unit adjacent to a matched number in the source must
  equal the extracted unit ("mg" vs "mcg" vs "ml"); this single check catches a
  disproportionate share of dangerous errors.
- `grounding.no_orphans` — every medication object in the payload must ground somewhere;
  a fully ungrounded object is a critical FAIL (this is the fabricated-drug detector).

**Family R: Reference validity**
Extracted values must exist in pinned reference datasets.

- `refdata.drug_exists` — brand/generic name against an Indian drug bundle. v0 bundle:
  CDSCO-approved drug list + NLEM + Jan Aushadhi generic list, normalized into one
  lookup table with alias map (brand → salt). Fuzzy lookup allowed for *retrieval*, but
  a fuzzy hit below threshold is ABSTAIN, not PASS.
- `refdata.dose_form_valid` — dose form ("tab", "syp", "inj") is a known form for that
  salt in the bundle.
- `refdata.dose_in_range` — extracted strength exists among marketed strengths for that
  salt (marketed-strength check, NOT a clinical dosing judgment — deliberately so; it
  answers "does 500mg paracetamol exist as a product?", not "should this patient take it?").
- `refdata.frequency_vocab` — frequency token ("BD", "TDS", "1-0-1", "SOS") parses
  against a closed grammar of Indian prescription shorthand.

### v0 — explicitly out of scope (non-goals)

- Drug–drug interaction checking (needs curated interaction DB; v1 candidate).
- Patient-contextual checks (age/weight-based dosing, renal adjustment) — this is the
  SaMD line; do not cross it in an unregulated OSS library.
- Auto-correction / suggestion of fixes.
- STT-specific verification (word-level timestamps instead of char spans) — the Evidence
  type is designed to extend to this, but v0 ships OCR/text only.
- Any LLM-as-judge fallback. If deterministic checks can't verify it, it ABSTAINs to a
  human. Adding a model inside the fence defeats the entire thesis.

## Options Considered

### Option A: Grounding-first (fidelity engine, refdata minimal)

| Dimension | Assessment |
|-----------|------------|
| Complexity | Low–Med (string alignment, normalization) |
| Weekend feasibility | High |
| Differentiation | High — nobody ships rigorous span-grounding for Indian artifacts |
| Standalone value | Medium — catches fabrication/alteration but not "valid-looking nonsense" |

**Pros:** Zero external data dependencies; works on any artifact type immediately; the
"no span, no claim" invariant is the memorable core idea.
**Cons:** Passes a faithfully-extracted but nonexistent drug name if OCR itself misread it.

### Option B: Refdata-first (Indian formulary validator, grounding minimal)

| Dimension | Assessment |
|-----------|------------|
| Complexity | Med — the work is data wrangling (CDSCO/NLEM normalization, alias maps) |
| Weekend feasibility | Medium — data cleaning eats the weekend |
| Differentiation | Medium — overlaps with what EMR vendors half-have internally |
| Standalone value | Medium — validates existence but not fidelity to the source |

**Pros:** The Indian drug bundle is itself a reusable asset others will adopt.
**Cons:** Without grounding, a hallucinated-but-real drug name passes; that's the worst
possible false PASS.

### Option C (chosen): Thin contract + both families at minimum viable depth, one artifact type

Ship the contract types and invariants as the stable core; implement Family G fully and
Family R with a rough-but-versioned drug bundle, prescriptions only.

**Pros:** The two families are complementary failure-mode covers — G catches
fabrication/alteration, R catches invalid-entity errors; neither alone closes the loop.
The contract (not the checks) is the abstractable asset. **Cons:** More surface than A;
the drug bundle will be embarrassing at first (ship it versioned and let it improve).

## Trade-off Analysis

The deep trade-off is **verification depth vs regulatory/epistemic honesty**. Every step
toward "clinical correctness" checking increases apparent value and quietly converts the
library into an unlicensed decision-support device while requiring judgment calls a
deterministic system cannot honestly make. v0 draws the line at *fidelity + existence*:
everything below the line is mechanically decidable, everything above it ABSTAINs to a
human. That line is also the moat — it is exactly what an LLM-judge product cannot
credibly promise.

Second trade-off: **fuzzy matching tolerance**. Too strict → ABSTAIN storms on noisy
OCR, users disable the fence. Too loose → false PASSes. Resolution: per-field-type
thresholds in the rulepack (free text lenient, drug names moderate, numbers/units exact),
and thresholds are versioned data, not code — tuning never changes the contract.

## Consequences

- **Easier:** adding artifact types (lab reports = same contract + LOINC-ish bundle);
  adding STT evidence kind; publishing benchmark results (determinism makes benchmarks
  reproducible by strangers, which is what earns OSS trust).
- **Harder:** anything requiring patient context; real-time streaming verification
  (contract is batch/per-document by design in v0).
- **Revisit at v1:** interaction checks behind an explicit opt-in flag; Rust core with
  Python bindings if throughput matters; ABDM/FHIR resource emission for PASS-verified
  extractions (the on-ramp play from the earlier discussion plugs in here).

## Weekend Cut (v0 definition of done)

1. [ ] Contract types + `verify()` skeleton with fail-closed aggregation and coverage calc
2. [ ] Family G: span_match (exact-after-normalization for numbers/units, fuzzy for names),
       unit_integrity, no_orphans
3. [ ] Family R: drug_exists against a first-cut bundle (CDSCO + NLEM, ~normalized,
       content-hashed, versioned `refdata-2026.07.0`)
4. [ ] Prescription payload schema (Pydantic) + frequency grammar for Indian shorthand
5. [ ] 20-prescription golden set from doctor friends (anonymized) with seeded errors:
       fabricated drug, mg→mcg swap, altered strength, invented frequency — report
       catch-rate per error class in the README
6. [ ] `report.to_audit_json()` — one JSON line per verification, hash-chained inputs

The README benchmark table (error class × catch rate × false-PASS rate) is the whole
distribution strategy. Ship that, not features.
