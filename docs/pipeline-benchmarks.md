# Pipeline benchmarks

Status: **extrapolation from validated measurements** — the 10-film real-corpus
pilot runs on the owner's machine (the implementation sandbox had no route to
archive.org). Two measurement sources are already validated:

1. `docs/detonation-ingest-findings.md`: **~1–1.5 min CPU per 20–63 min film**
   including 1 fps refinement (3 contrasting DOE films, 2026-07).
2. Synthetic-fixture run in CI (this repo, 2026-07-20): end-to-end state
   machine verified — 3 films, parallel workers, kill-resume, bit-identical
   reruns; scan+refine+sheet ≈ 0.7–1.4 s per 45–80 s clip with the CLIP stub.
   (Stub timing bounds ffmpeg+I/O only; real CLIP adds the per-frame scoring
   measured in the findings doc.)

## Measured inputs

| Input | Value | Source |
|---|---|---|
| Analysis, long DOE film (20–63 min) | 1–1.5 min CPU | findings doc |
| Analysis, LLNL short (30–60 s) | seconds | plan cost model (frame count ∝ duration) |
| Download, DOE 512 Kb derivative | ≈ 4–6 MB/min → 60 min ≈ 300 MB | derivative sizes (e.g. `gov.doe.0800014_512kb.mp4` = 78 MB / 18 min, verified 2026-07-20) |
| Download, LLNL short | < 10 MB (e.g. 2.2 MB / 49 s, verified 2026-07-20) | `youtube-PFmyORjeUbc` metadata |
| CLIP model RAM | ~600 MB per worker | findings doc |

## Extrapolation

| Corpus | Films | Compute (CPU-min) | Download (GB) | Scratch disk (GB, delete-after-analysis) |
|---|---|---|---|---|
| T0 (curated) | 24 | ~25–35 | ~5–7 | < 2 rolling |
| T0–T2 (v1) | ~100 | ~90–140 | ~15–25 | < 5 rolling |
| T0–T2 + triaged T3 | ~250 | ~200–320 | ~40–70 | < 10 rolling |
| Full discovery set | 500 | ~400–650 | ~80–140 | < 20 rolling |

Assumes `--workers 2` (2×600 MB CLIP RAM) and download concurrency 2 with
backoff (IA pacing). Downloads dominate wall-clock; analysis is CPU-trivial.
**Conclusion: the full T0–T2 run is comfortably feasible on one machine in an
afternoon; 500 films is a weekend of unattended downloads.**

## Real 10-film pilot (run before Phase 2)

```bash
node scripts/ia_corpus_search.mjs && node scripts/ia_harvest.mjs   # if not yet done
./.venv/bin/python scripts/detect_batch.py --manifest data/corpus/films_harvested.jsonl \
    --tier T2 --limit 5 --workers 2
./.venv/bin/python scripts/detect_batch.py --films-json data/films.json --limit 5 --workers 2
./.venv/bin/python scripts/validate_groundtruth.py
```

Record here: per-stage timings from `.cache/detonations/_batch/summary.json`,
per-minute-of-video cost, and the review-load estimate (events × ~10 s glance
per contact sheet + medium-confidence event review time).

| Pilot metric | Value |
|---|---|
| Films completed | _pending_ |
| Failures | _pending_ |
| Mean analysis s per long film | _pending_ |
| Mean analysis s per LLNL short | _pending_ |
| Events detected (high/medium) | _pending_ |
| Review-load estimate | _pending_ |
