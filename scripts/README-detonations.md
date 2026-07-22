# Detonation detection pipeline — quickstart

Offline, CPU-only, no API keys. Finds the detonation timestamp(s) in each
declassified nuclear-test film with zero-shot CLIP and writes timestamps +
scores + IA deep links. See `docs/detonation-ingest-findings.md` for the
validation writeup and `ground-zero-corpus-dataset.md` for the full plan.

## Setup

```bash
python3 -m venv .venv
./.venv/bin/pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
./.venv/bin/pip install -r scripts/requirements.txt
# ffmpeg + ffprobe must be on PATH (apt/brew). First run downloads the CLIP
# model (~600 MB) into .cache/hf — after that everything is offline.
```

## Single film

```bash
# film must be in data/films.json; downloads the smallest IA derivative first
node scripts/ia_download.mjs <film_id> <ia_identifier>
./.venv/bin/python scripts/detect_detonations.py <film_id>

# or straight from an IA identifier (no films.json entry needed)
node scripts/ia_download.mjs <key> gov.doe.0800012
./.venv/bin/python scripts/detect_detonations.py --ia-id gov.doe.0800012 --key <key>
```

Outputs per film in `.cache/detonations/<key>/`:
`detonations_clip.json` (events + provenance, deterministic),
`annotated_contact.png` (review artifact), `stage_durations.json` (timings),
`state.json` (batch state machine).

## Batch (kill-safe, resumable)

```bash
# corpus manifest (after: node scripts/ia_corpus_search.mjs && node scripts/ia_harvest.mjs)
./.venv/bin/python scripts/detect_batch.py --manifest data/corpus/films_harvested.jsonl --workers 2
# or the curated site list
./.venv/bin/python scripts/detect_batch.py --films-json data/films.json --workers 2
# useful flags: --limit 10 · --tier T2 · --only-status failed · --keep-video
```

State lives in `.cache/detonations/<key>/state.json`; reruns are no-ops;
`kill -9` mid-film is safe (tmp-file + atomic rename). Videos are deleted
after analysis by default (disk budget) — pass `--keep-video` to retain.
Aggregates: `.cache/detonations/_batch/summary.json`, `_batch/failures.jsonl`.

RAM: ~600 MB per worker (one CLIP model each). Default `--workers 2`.

## Quality gate

```bash
./.venv/bin/python scripts/validate_groundtruth.py
```

Precision/recall against `data/corpus/groundtruth.json`. **Must be green
before any prompt/threshold change is merged**, and before Phase 2 starts.

## Test seam

`GZ_CLIP_STUB=1` swaps CLIP for a deterministic luminance stub (no model
download) — used by pipeline self-tests/CI only. Never set it for real runs.
