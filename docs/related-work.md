# Related work — how is medfence different?

Survey done July 2026. The *surrounding* space is crowded; the exact niche —
a deterministic, fail-closed verification harness gating clinical extraction on
span grounding + versioned reference data — appears to be empty. Corrections
welcome: if you know a project that belongs here, open an issue.

## Closest neighbors

| Project | What it is | How medfence differs |
|---|---|---|
| [google/langextract](https://github.com/google/langextract) | LLM extraction library that maps extractions to exact char intervals in the source; medication examples included | It's an **extractor** that grounds its *own* output as a byproduct; medfence is an **independent verifier of any extractor's output**, adds reference-data validity, three-state verdicts, coverage, and audit hashing. LangExtract explicitly disclaims medical use |
| [microsoft/clinical-self-verification](https://github.com/microsoft/clinical-self-verification) | LLM self-verification with evidence spans for clinical extraction (Gero et al. 2023) | Same problem statement, **LLM-based and non-deterministic** solution; research code; no reference data, no verdict contract |
| Rx Strategist ([arXiv:2409.03440](https://arxiv.org/abs/2409.03440)) | Multi-stage LLM agents verifying prescriptions (dose, indication, interactions) | Same document type, opposite philosophy: it makes the **clinical-appropriateness judgments medfence refuses** (the SaMD line), and does so with LLM agents. No public code found |

## General guardrail / grounding tooling

| Project | Grounding mechanism | Why it's not this |
|---|---|---|
| [Guardrails AI](https://github.com/guardrails-ai/guardrails) | `provenance_embeddings` (cosine distance), `provenance_llm` (LLM judge) | Probabilistic, threshold-tuned, not reproducible across model versions; "refrain" is a generic filter, not a first-class evidenced verdict |
| [NeMo Guardrails](https://github.com/NVIDIA-NeMo/Guardrails) | LLM self-checking rails | Dialogue safety; verification is model-based |
| [RefChecker](https://github.com/amazon-science/RefChecker), MiniCheck, [Vectara HHEM](https://github.com/vectara/hallucination-leaderboard) | Claim triplets / NLI classifiers | Probabilistic scores, general-domain, no fail-closed gate |
| RAGAS / TruLens / DeepEval | LLM-as-judge faithfulness metrics | Offline eval tooling, not a runtime gate |
| Outlines / Instructor / LMQL | Constrained decoding, schema validation | Validate **shape**, not truth: no check against the source document or reference data |

## Reference-data tooling

- **RxNorm ecosystem** (NLM APIs, MedXN, cTAKES, [MedCAT](https://github.com/CogStack/MedCAT)) — US/UMLS-centric normalizers and entity linkers, not fail-closed verifiers; no Indian drug coverage.
- **India-specific**: only raw datasets exist ([junioralive/Indian-Medicine-Dataset](https://github.com/junioralive/Indian-Medicine-Dataset), Kaggle dumps, a fuzzy-lookup MCP server). No versioned, content-hashed, verification-oriented Indian drug bundle was found in the open — medfence's seed bundle is a first cut at one.

## What holds up as differentiated

1. **Deterministic, pure-function verification** — every grounding checker surveyed puts a model in the loop; medfence's bit-identical reproducibility claim is unique among the tools found.
2. **ABSTAIN as a first-class verdict** — shipped tools have nothing equivalent; the idea appears only in academic proposals (proof-carrying certificates, claim-selective certification).
3. **Exact span grounding of numeric values** (strengths, doses) against OCR text with unit-adjacency — appears only as a single feature in a 2026 confidence-scoring paper ([arXiv:2606.24420](https://arxiv.org/pdf/2606.24420)).
4. **Versioned Indian drug reference bundle** with content-hash pinning.
5. **The SaMD self-limitation** — every domain competitor goes the other way.

Honest caveat: each ingredient is a known idea. The novelty is the composition
and the stance (fail-closed, deterministic, regulatorily self-limiting,
India-first), not any single mechanism.
