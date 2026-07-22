# Hermes handoff — run the Ground Zero detonation pipeline on the VPS

**Mission:** execute the corpus → detection → review → dataset pipeline end-to-end
and ship dataset v1.0.0. The plan is `ground-zero-corpus-dataset.md`; what's
already built and why is `docs/implementation-status.md`. This document is the
runbook — follow it in order, check every gate before proceeding, and stop on
any red gate rather than improvising around it.

Current repo state (master): corpus discovered (164 candidates) and harvested
(97 films, `data/corpus/films_harvested.jsonl`, all license-cleared),
pipeline fully implemented, site integrated. **No real film has been analyzed
yet** — that's your job. Everything below runs on the VPS; nothing here needs
the original build sandbox.

## 0. VPS requirements

- Linux x86_64, ≥ 4 GB RAM free (2 CLIP workers × ~600 MB + OS), ≥ 30 GB free disk
- `ffmpeg` + `ffprobe` on PATH (`apt install ffmpeg`)
- Node ≥ 18, Python ≥ 3.10, git
- Outbound HTTPS to `archive.org` and `huggingface.co` (one-time model fetch)
- Git push credentials for `michaelcolenso/ground-zero` (your own token/SSH)

## 1. Setup (~10 min)

```bash
git clone https://github.com/michaelcolenso/ground-zero.git && cd ground-zero
python3 -m venv .venv
./.venv/bin/pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
./.venv/bin/pip install -r scripts/requirements.txt
npm run build        # expect: 16 operations · 24 films · 48 pages
```

Then refresh the corpus cache (upgrades the relay-harvested manifest in place;
~10 min at ≤2 req/s, resumable — safe to re-run):

```bash
node scripts/ia_corpus_search.mjs     # optional: refreshes candidates incl. T3
node scripts/ia_harvest.mjs           # fills .cache/ia_meta, rewrites films_harvested.jsonl
```

Expect: `harvested ~97 film(s)`, buckets `us-gov-pd` + `mirror-of-us-gov`, and
`review-exclude` only for genuinely excluded items (stock footage, NC licenses,
feature films). If PeriscopeFilm rows appear without `review-exclude`, the
harvester exits 1 — stop and check.

## 2. Pilot — 10 films, then the quality gate (~1 h)

The CLIP model (~600 MB) downloads to `.cache/hf` on first detection.

```bash
# the 3 hand-labeled ground-truth films first (they're the gate):
node scripts/ia_download.mjs sandstone-general gov.doe.0800003
node scripts/ia_download.mjs crossroads-able  gov.doe.0800002
node scripts/ia_download.mjs ivy-mike         gov.doe.0800012
./.venv/bin/python scripts/detect_detonations.py sandstone-general crossroads-able ivy-mike
# then 7 LLNL shorts (fast; picks small derivatives automatically):
./.venv/bin/python scripts/detect_batch.py --manifest data/corpus/films_harvested.jsonl \
    --tier T2 --limit 7 --workers 2 --keep-video
```

Sanity expectations (from `docs/detonation-ingest-findings.md`):
- `sandstone-general`: 5 events ≈ 02:55 / 07:56 / 14:16 / 15:32 / 18:05
- `ivy-mike`: Mike mushroom sequence ≈ 55:07–57:07 with score ≈ 1.0
- LLNL 30–60 s rolls: 0–2 events each; 1–7 s clips (28633 GMX, 28652, Ray 17481)
  may legitimately have 0

**Gate — must be green before scaling:**

```bash
./.venv/bin/python scripts/validate_groundtruth.py
```

- Green → proceed. Red → do NOT scale; inspect
  `.cache/detonations/<id>/annotated_contact.png`, and only touch prompts/
  thresholds in `scripts/clip_classify.py` / `detect_detonations.py` if a fix
  keeps the gate green on re-run.
- While the pilot runs, hand-label the 7 `pending_labeling` films in
  `data/corpus/groundtruth.json` (watch the IA embeds), flip
  `pending_labeling` to remove the flag, and re-run the gate.

## 3. Full run — T0 then T1+T2 (~one afternoon, unattended)

```bash
./.venv/bin/python scripts/detect_batch.py --films-json data/films.json --workers 2
./.venv/bin/python scripts/detect_batch.py --manifest data/corpus/films_harvested.jsonl --workers 2
./.venv/bin/python scripts/validate_groundtruth.py   # still green
```

- Kill-safe: `kill -9`, reboot, OOM — just re-run the same command; done films
  are skipped and reruns are bit-identical.
- Videos are deleted after analysis by default (rolling disk < 5 GB).
  19.6 h of video, ~5.1 GB downloads total.
- Expect a few failures; triage with
  `./.venv/bin/python scripts/detect_batch.py --manifest ... --only-status failed`
  and read `.cache/detonations/_batch/failures.jsonl`.
- Optional: `--workers 3` only if RAM ≥ 6 GB free. Do not raise
  `--download-concurrency` above 2–3 (IA pacing).

## 4. Human review (~2–3 sessions)

```bash
./.venv/bin/python scripts/build_review_pack.py    # → review/index.html + queue.json
```

Follow `docs/review-protocol.md` exactly: 100% of class (a) zero-detection shot
films and (b) medium-confidence events; 10% sample of (c). 25-film sittings.
Log to `data/corpus/review_log.csv`; corrections go ONLY into
`data/corpus/review_overrides.json` (never edit detector output). Recurring FP
classes → tune the prompt bank, re-run the gate, then re-run affected films
(delete their `.cache/detonations/<key>/` dirs first).

## 5. Ship dataset v1.0.0

```bash
npm run dataset:build        # builds + validates + rebuilds the site
npm run dataset:validate     # schema gate
```

- Fill the pending numbers in `dataset/DATASET.md` (pilot table, review
  precision/recall) and `docs/pipeline-benchmarks.md` from
  `.cache/detonations/_batch/summary.json` + the review log.
- Commit + push. Then release:
  ```bash
  git tag dataset-v1.0.0 && git push origin master --tags
  ```
  Enable the repo in Zenodo beforehand so the tag mints the DOI; backfill the
  DOI into `dataset/CITATION.cff` + `dataset/DATASET.md`, commit as v1.0.1 PATCH.
- Deploy the site (needs Cloudflare creds, or hand this step back):
  `wrangler pages deploy public --project-name ground-zero-bjc`

## Guardrails (hard rules)

1. **Never** set `GZ_CLIP_STUB=1` outside tests — it replaces CLIP with a fake scorer.
2. The quality gate must be green before scaling and before every merge of
   prompt/threshold changes.
3. Dataset corrections only via `review_overrides.json`; never hand-edit
   `detonations*.json` outputs.
4. Only `license_bucket` ≠ `review-exclude` films may be analyzed (the batch
   runner enforces this — don't bypass it).
5. Re-run commands freely: every stage is idempotent and resumable.

## Definition of done

- [ ] `validate_groundtruth.py` green on 10 labeled films
- [ ] `_batch/summary.json`: ≥ 90 films done, failures triaged
- [ ] Review coverage: 100% of queue classes (a)+(b), ≥ 10% of (c), logged
- [ ] `dataset:validate` green; DATASET.md numbers filled
- [ ] `dataset-v1.0.0` tag pushed, Zenodo DOI minted and backfilled
- [ ] Site deployed with `/detonations/` populated
