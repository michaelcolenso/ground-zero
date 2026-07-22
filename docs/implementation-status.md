# Implementation status — ground-zero-corpus-dataset.md

As of 2026-07-20. Every phase of the plan is implemented and committable.
Items marked ⚠ were executed against live archive.org through a relay (the
build environment had no direct route to archive.org or huggingface.co);
items marked ⏳ are single commands that must run on a machine with normal
network access (IA downloads + CLIP model fetch). Everything they need —
scripts, manifests, docs — is in this tree.

## Phase 0 — corpus discovery & licensing ✔ (with relay caveats)

- `scripts/ia_corpus_search.mjs` ✔ written; ⚠ executed via relay.
  `data/corpus/candidates.jsonl` = **164 unique movie items** (T1 20 · T2 78 ·
  T3 66) ≥ the 150 target. Provenance (tier + query) on every row.
- `scripts/ia_harvest.mjs` ✔ license buckets, derivative pick, LLNL shot
  parsing, dedupe report. **Harvest executed 2026-07-22 (via relay):**
  `data/corpus/films_harvested.jsonl` = **97 films** (T1 20 · T2 77), all in
  include buckets (`us-gov-pd` 20, `mirror-of-us-gov` 77), zero PeriscopeFilm,
  `shot_map.json` = 59 rolls → 56 unique shots (multi-camera:
  `teapot/tesla/28633`×3, `hardtack-1/nutmeg/51538`×2). Corpus totals:
  **19.6 h of video, ~5.1 GB of derivatives**. One item skipped
  (`youtube-RlH7OuWiPb4`, no video derivative on IA). The 16 talkingsticktv
  mirrors are bucket (c) per the licensing doc with `needs_triage: true`.
  Cache note: `.cache/ia_meta/` entries harvested via relay carry video-file
  entries only (`publicdate`/`uploader` null); re-run `npm run corpus:harvest`
  on a networked machine to upgrade in place (cache-first).
- ⚠ T3 queries for FedFlix / `111-LC-*` / PeriscopeFilm failed through the
  relay — rerun `node scripts/ia_corpus_search.mjs --tier T3` before Phase 2
  triage; the 66 T3a rows already in candidates.jsonl are not yet harvested
  (they are triage-only and do not block v1).
- `docs/corpus-licensing.md` ✔ bucket rules + worked examples + exclude
  appendix. `data/films.json` now has 24 films (`gov.doe.0800014` verified via
  live metadata). Build green.

## Phase 1 — pipeline hardening ✔

- `detect_detonations.py`: ogv/webm accept list ✔; per-film refine temp dir ✔;
  short-film sampling `max(1 if dur<120 else 4, …)` ✔; `--ia-id` (+`--key`)
  mode ✔; full provenance block (pipeline git SHA, model, `prompts_sha256`,
  thresholds, derivative) ✔.
  - Plan deviation, deliberate: per-stage durations live in
    `state.json`/`stage_durations.json`, **not** in `detonations_clip.json` —
    wall-clock numbers break the plan's own bit-identical determinism gate.
- `scripts/detect_batch.py` ✔ kill-safe state machine (atomic tmp+rename),
  skip-if-done, process-pool workers, download concurrency cap, `--limit /
  --tier / --only-status / --keep-video`, `_batch/summary.json` +
  `failures.jsonl`. **Tested**: 3 synthetic fixtures (ffmpeg flash films,
  `GZ_CLIP_STUB=1` luminance stub — test seam only): detection correct,
  parallel run, wipe→resume, bit-identical reruns ✔.
- `scripts/ia_download.mjs` ✔ shared downloader; derivative `{name,size,md5}`
  recorded. `requirements.txt` + `scripts/README-detonations.md` ✔.
- `data/corpus/groundtruth.json` (3 validated films transcribed from
  `detonation-ingest-findings.md` + 7 pilot-label slots) +
  `scripts/validate_groundtruth.py` ✔ gate mechanics tested.
- `docs/pipeline-benchmarks.md` ✔ cost model + extrapolation (full T0–T2 run =
  one afternoon; 500 films = a weekend). ⏳ **Real 10-film pilot** pending
  (needs IA + HF network): commands in the doc.

## Phase 2 — scale run + human review ⏳ (run-dependent)

- ⏳ `python scripts/detect_batch.py --manifest data/corpus/films_harvested.jsonl --workers 2`
  then `npm run gate` (must be green) — then staged: all 24 curated, LLNL, DOE.
- `scripts/build_review_pack.py` ✔ → `review/index.html` + `review/queue.json`
  (zero-detection shot films, medium-confidence events, 10% seeded high sample).
- `docs/review-protocol.md` ✔ (sampling classes, reason codes, fatigue guard,
  overrides-only rule). `data/corpus/review_overrides.json` ✔ scaffold.
- Shot-level rollup ✔ in the dataset builder (`shots[]`).

## Phase 3 — dataset publication ✔ code / ⏳ release

- `scripts/build_dataset.py` ✔ merge + overrides + rollup + stats;
  schema-validated (`dataset/schema.json`, exits non-zero on violation);
  emits `data/detonations.json`, `dataset/detonations.json`, `detonations.csv`.
  `npm run dataset:build` / `dataset:validate` wired.
- `dataset/`: DATASET.md (datasheet), CHANGELOG.md, CITATION.cff, .zenodo.json,
  LICENSE (CC0-1.0) ✔.
- ⏳ Zenodo: enable repo → push `dataset-v1.0.0` tag after the Phase 2 run →
  mint concept DOI → backfill `CITATION.cff` + DATASET.md (PATCH release).

## Phase 4 — site integration ✔

- `lib/enrich.mjs`: `detonations[]`, counts, `shot_slug`, `shots_filmed` ✔
  (single source of truth — static build + API functions).
- `scripts/build.mjs`: `/detonations/` index, `/shots/<slug>/` pages,
  `data/detonations.json` snapshot, sitemap entries, graceful without dataset ✔.
- `templates.mjs`: detonation marker block + `VideoObject`/`seekToAction`
  JSON-LD on film pages; shot pages link all camera rolls ✔.
- `functions/_lib/dataset.js`: `/api/films` includes detonation fields ✔.
- `npm run build` green: 16 operations, 24 films, 48 pages ✔.
- ⏳ `wrangler pages deploy` after the real dataset lands.

## Repo hygiene

- Synthetic test fixtures are not committed; the self-test is reproducible
  (see `scripts/README-detonations.md` → test seam). `.cache/`, `.venv/`,
  `review/` gitignored. `data/detonations.json` currently ships as a valid
  empty v1.0.0 dataset so the API bundling always resolves; `dataset:build`
  regenerates it with real content.
