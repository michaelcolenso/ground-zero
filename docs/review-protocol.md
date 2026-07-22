# Human-review sampling protocol (Phase 2)

The detector is good but not perfect (known residual FPs: bright smoke, radar;
known hard modes: faded color, B&W underwater, title-card-heavy rolls). Human
review is focused where errors are likely, not spread thin.

## What gets reviewed

| Class | Coverage | Why |
|---|---|---|
| (a) Films with **zero detections** where a detonation is expected — every LLNL single-shot roll | **100%** | A shot roll with no hit is suspicious (many will be true negatives: instrumentation, blast-effects-only, tower shots) |
| (b) **Medium-confidence** events (0.85 ≤ score < 0.95) | **100%** | These decide the precision of the published dataset |
| (c) **High-confidence** events (≥ 0.95) | **10% random sample**, stratified by tier, deterministic seed (default 42) | Recall/precision estimate for the dataset datasheet |

`scripts/build_review_pack.py` generates `review/index.html` (contact sheet +
event table + `?start=` verify links per film) and `review/queue.json` (the
exact films/events in each class).

## How to review

1. Open `review/index.html`. One glance at the annotated contact sheet verifies
   most films; click ▶ verify (IA embed at `t−2s`) for anything ambiguous.
2. Work in **25-film sittings** (fatigue guard). Spot re-review 5% of a sitting
   for self-agreement.
3. Log every decision to `data/corpus/review_log.csv`:

```
film,event_t,decision,reason_code,reviewer,date
youtube-PFmyORjeUbc,24,confirm,,mc,2026-07-25
gov.doe.0800003,812,reject,fp_bright_smoke,mc,2026-07-25
```

- `decision`: `confirm` | `reject` | `add` (for a missed detonation)
- fixed reason-code vocabulary:
  - FPs: `fp_bright_smoke`, `fp_radar`, `fp_sky_cut`, `fp_title_card`,
    `fp_animation`, `fp_sun_glint`, `fp_aircraft`, `fp_cloud`, `fp_other`
  - misses: `miss_faded_fireball`, `miss_bw_underwater`, `miss_short_roll`,
    `miss_other`

## Overrides, never edits

Confirmed FPs and confirmed misses are recorded **only** in
`data/corpus/review_overrides.json` (applied by `scripts/build_dataset.py`).
Dataset output JSON is never hand-edited.

Recurring FP classes are first fought **at the source**: add/tune negative
prompts in `scripts/clip_classify.py`, then re-run
`scripts/validate_groundtruth.py` — a prompt change that regresses the gate
does not merge. Overrides remain for the residue.

## Reporting

After each review wave, record in `dataset/DATASET.md` (via the builder):
reviewed-event precision (target ≥ 95% after overrides), recall estimate from
the ground-truth set, and review coverage (must be 100% of classes (a)+(b) and
≥10% of (c)).
