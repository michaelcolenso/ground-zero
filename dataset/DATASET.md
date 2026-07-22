# Ground Zero Detonations — Dataset Datasheet

Detonation timestamps in declassified U.S. nuclear test films on the Internet
Archive, produced by an offline, CPU-only, zero-shot CLIP pipeline and verified
under a human sampling protocol. **No video or frames are redistributed** —
the dataset contains identifiers, timestamps, scores, provenance, and IA deep
links only. Films stream from archive.org.

Datasheet follows Gebru et al., "Datasheets for Datasets" (2021).

## Motivation

The declassified films have been public for decades, but finding the actual
detonation inside a 60-minute reel meant scrubbing by hand. This dataset pins
every detonation to a second-accurate timestamp so researchers, educators, and
the Ground Zero site can deep-link straight to the blast
(`https://archive.org/embed/<identifier>?start=<t-2>`).

## Composition

- `detonations.json` — canonical release. Top block: `dataset_version`,
  `generated_at`, `license` (CC0-1.0), `pipeline` (git SHA, model, prompt-bank
  hash, thresholds), `citation`. `films[]` keyed by `ia_identifier`, each with
  `events[]` `{t, timecode, score, confidence, window, embed_at,
  review_status}`. `shots[]` is the shot-level rollup (the same shot filmed by
  N camera rolls is one shot with `films[]` linked — per-roll event times are
  relative to each roll and are not cross-comparable).
- `detonations.csv` — one row per event.
- `schema.json` — JSON Schema; `npm run dataset:validate` enforces it.

## Collection process

1. Corpus discovery on archive.org advancedsearch (tiered query set —
   `scripts/ia_corpus_search.mjs`), license triage into buckets
   (`docs/corpus-licensing.md`); only U.S.-Government/PD-compatible items
   advance.
2. Smallest mp4 derivative downloaded per film (`scripts/ia_download.mjs`);
   derivative `{name,size,md5}` recorded.
3. Detection (`scripts/detect_detonations.py`): adaptive coarse scan
   (every `clamp(dur/250, 1..12)` s) → zero-shot CLIP ViT-B/32
   (`openai/clip-vit-base-patch32`, CPU) detonation-mass scoring →
   sustained-run clustering → 1 fps peak refinement → thresholds: scan cutoff
   0.85; keep if score ≥ 0.95, or sustained run ≥ 2 frames ≥ 0.90; events
   within 45 s merged.
4. Human review per `docs/review-protocol.md`: 100% of zero-detection shot
   films and medium-confidence events; 10% stratified sample of
   high-confidence events. Corrections via `review_overrides.json` only —
   detector output is never hand-edited.

## Cleaning / quality

- Quality gate: `scripts/validate_groundtruth.py` vs.
  `data/corpus/groundtruth.json` (hand-labeled films spanning faded color,
  B&W underwater, multi-shot compilations, LLNL rolls). Precision/recall from
  the gate and the review waves are recorded below; **any prompt/threshold
  change must keep the gate green.**
- Determinism: eval-mode model, fixed prompts, deterministic ffmpeg frame
  selection; reruns are bit-identical (CI-verified on synthetic fixtures).
- Current quality numbers: _populated after the Phase 1 pilot + Phase 2 review
  waves — see CHANGELOG. Validated in the prototype findings doc: Mike
  mushroom 0.9999 vs. animated diagram 0.007; residual FP classes bright
  smoke / radar handled by prompt bank + overrides._

## Uses

Deep-linking, chaptering compilation reels, shot-level cross-film alignment,
teaching, timeline/map visualization. Not for: yield estimation, yield or
policy inference from imagery, or any identification of individuals.

## Distribution & maintenance

CC0-1.0 (code remains MIT). Versioned semver — MAJOR schema change, MINOR new
films/events, PATCH corrections — with git tags `dataset-vX.Y.Z` and a DOI via
Zenodo (concept DOI always resolves to the latest version). Maintained in the
ground-zero repo; corrections land as PATCH releases through the override
mechanism.

## Known limitations

- LLNL shot rolls are 30–60 s single-camera scans; some contain **no
  detonation** (instrumentation, blast-effects-only, tower shots) — a
  zero-event film is not necessarily a miss; class (a) of the review protocol
  exists for exactly this.
- The same shot appears in several films (different camera rolls); use
  `shots[]`, not raw film counts, to count detonations.
- T3 discovery-tier coverage is partial (human triage); the talkingsticktv
  mirror titles could not all be cross-checked against LLNL originals.
- Scores are softmax mass over a fixed prompt bank, not calibrated
  probabilities; compare within a `prompts_sha256` only.
