# Dataset changelog

Versioning: MAJOR = schema change · MINOR = new films/events · PATCH = corrections.
Tags: `dataset-vX.Y.Z`. Corrections land via `data/corpus/review_overrides.json` only.

## 1.0.0 — initial release (pending Phase 2 scale run)

- Corpus: T0–T2 (curated 24 + DOE `gov.doe.08*` + LLNL `llnlnucleartests` +
  LLNL YouTube mirrors), license-triaged per `docs/corpus-licensing.md`.
- Pipeline: CLIP ViT-B/32 zero-shot, thresholds {scan 0.85, keep 0.95 /
  sustained 0.90, merge 45 s}; prompt bank sha256 in `pipeline.prompts_sha256`.
- Review: protocol v1 (`docs/review-protocol.md`); quality numbers recorded in
  DATASET.md after the review waves.
- Note: `detonations_clip.json` provenance excludes per-stage wall-clock
  durations by design (determinism gate requires bit-identical reruns);
  durations live in the batch runner's `state.json` instead.
