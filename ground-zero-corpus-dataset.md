# Ground Zero — Scaling Detonation Detection to the Full Declassified Corpus

**Implementation plan · 2026-07-19 · read-only research verified against repo HEAD and live archive.org**

Goal: run the existing offline CPU detonation-detection pipeline (`scripts/detect_detonations.py` + `scripts/clip_classify.py`) over the full declassified U.S. nuclear-test film corpus on the Internet Archive (hundreds of films), then publish the results as a standalone, versioned, DOI-citable open dataset, and surface it on ground-zero-bjc.pages.dev.

---

## 0. Verified current state (grounding for every step below)

**Repo (codeload tarball HEAD, verified 2026-07-19):**

- `scripts/detect_detonations.py` (194 lines): per-film pipeline. Requires the film to exist in `data/films.json` (keys on `id`, reads `ia_identifier`); requires a pre-downloaded `.mp4` in `.cache/detonations/<film_id>/`; adaptive coarse scan every `clamp(dur/250, 4, 12)`s → CLIP scoring → sustained-run clustering → 1 fps peak refinement → annotated contact sheet → `.cache/detonations/<id>/detonations_clip.json`. Thresholds: scan cutoff 0.85; keep if `score ≥ 0.95` or (`n ≥ 2` and `≥ 0.90`); merge events within 45 s.
- `scripts/clip_classify.py` (69 lines): zero-shot CLIP ViT-B/32 (`openai/clip-vit-base-patch32`), CPU, 4 positive / 11 negative prompts, softmax "detonation mass".
- `scripts/ingest-detonations.mjs` (225 lines): the downloader — picks the **smallest IA video derivative** (mp4|m4v|ogv|webm) via `https://archive.org/metadata/<id>`, `curl`s it into `.cache/detonations/<id>/`. (Its luminance detector is superseded; docs/detonation-ingest-findings.md explains why.)
- `docs/detonation-ingest-findings.md`: validated on 3 contrasting films; **~1–1.5 min CPU per 20–63 min film** incl. refinement; confirmed Mike mushroom = 0.9999, known trap (animated diagram) = 0.007; residual FPs: bright smoke, radar.
- `data/films.json`: 23 films, schema `{id, operation_id, title, ia_identifier, ia_url, downloads, creator, yield_kt, test_name, test_date, location}`.
- Build (`scripts/build.mjs`) consumes only `data/{operations,films}.json` via `lib/enrich.mjs` (the single source of truth, shared with `functions/api/*`), emits `public/data/*.json` snapshots. **No detonation data is wired into the site or API yet** — the detector output lives entirely in gitignored `.cache/`.
- `.gitignore` already excludes `.cache/` and `.venv/`; **no `requirements.txt` exists** (setup instructions live only in the findings doc); `package.json` has no pipeline scripts.
- Two latent bugs that matter at scale: `find_video()` globs only `*.mp4` while the downloader accepts m4v/ogv/webm; `refine()` uses a **shared** temp dir `CACHE/_refine` — a race if films are ever processed concurrently.

**IA corpus (live advancedsearch/metadata, verified 2026-07-19):**

| Tier | Query / collection | Count | Notes |
|---|---|---|---|
| T0 | current `data/films.json` | 23 | curated, site-ready |
| T1 | `identifier:gov.doe.08*` | 20 | films.json covers 19 + `gov.doe.0800014` ("Damage and Destruction") is **missing** from the site |
| T2 | `collection:llnlnucleartests` | 60 | LLNL shot-level scans, `youtube-*` mirror ids, titles like `Operation Castle - Koon 24604`; tiny files (36 s, 490×360, ~0.8 MB mp4); no `licenseurl` (US Gov work) |
| T2b | `creator:"Lawrence Livermore National Laboratory"` | 61 | ~overlaps T2; plus `title:"Declassified U.S. Nuclear Test Film"` (17) — expect **~75–85 unique** after dedupe |
| T3 | discovery set: FedFlix, NARA (`111-LC-*`), PeriscopeFilm, uwlibraries, folkscanomy, title/subject searches | 100–300+ | noisy, needs human triage; **PeriscopeFilm = commercial licensor, exclude by default** |

LLNL's full project is ~750 scanned films (LLNL YouTube channel, 2017); only a subset is mirrored on IA. **v1 stays IA-only** (the site streams from IA and deep-links `?start=`; nothing is rehosted). Multiple LLNL films often cover the *same shot* from different cameras (e.g. five "Teapot - Tesla" rolls) → dataset needs a shot-level grouping, not just film-level.

**Cost model (validated against findings doc + derivative sizes):** analysis ≈ 1–1.5 min per long film, seconds per LLNL short; downloads dominate (DOE 512 Kb derivatives ≈ 4–6 MB/min → 60 min ≈ 300 MB; LLNL shorts < 10 MB). For ~250 films: **~40–70 GB scratch disk**, CPU-only, parallelizable across 2–4 workers. No GPU, no API cost.

**Guiding constraints (from README/SPEC/findings):** never rehost video — commit only timestamps, scores, provenance, and IA deep links; deterministic, offline, CPU-only; one source of truth (`lib/enrich.mjs`); reproducible — fix errors by improving prompts/thresholds, record hand decisions as overrides, never hand-edit dataset output.

---

## Phase 0 — Corpus discovery, licensing, metadata harvest
**Depends on: nothing · Deliverable: a deduplicated, license-triaged candidate manifest**

### Tasks

1. **Corpus search script — create `scripts/ia_corpus_search.mjs`.** Runs the tiered query set against `https://archive.org/advancedsearch.php` (fields: `identifier,title,creator,collection,date,year,downloads,licenseurl,mediatype`), paginates (`rows=200`, `page=N`), and appends every hit to `data/corpus/candidates.jsonl` with `tier` and `query` provenance. Queries (all verified live):
   - T1: `identifier:gov.doe.08*`
   - T2: `collection:llnlnucleartests`; `creator:"Lawrence Livermore National Laboratory"`; `title:"Declassified U.S. Nuclear Test Film"`
   - T3 (flag `needs_triage: true`): `mediatype:movies AND (title:(nuclear test) OR subject:"nuclear weapons testing" OR subject:"atomic bomb") AND year:[1945 TO 1963]`; `collection:FedFlix AND (nuclear OR atomic)`; `identifier:111-LC-*`; `collection:PeriscopeFilm AND (atomic OR nuclear)` (auto-flag `license_bucket:"review-exclude"`).
2. **Metadata harvester — create `scripts/ia_harvest.mjs`.** For each candidate: fetch `https://archive.org/metadata/<id>` at ≤2 req/s, cache raw response to `.cache/ia_meta/<id>.json` (skip if cached), normalize to `data/corpus/films_harvested.jsonl` using the films.json schema **plus** corpus fields: `{collections[], licenseurl, runtime_s, derivative:{name,size,md5}, mediatype, publicdate, uploader, tier, license_bucket, dedupe_key}`. Derivative pick = same smallest-mp4 policy as `scripts/ingest-detonations.mjs`.
3. **Dedupe + shot parsing.** `dedupe_key`: normalized `(operation, shot_name, camera_roll)` parsed from LLNL titles (`Operation <X> - <Shot> <roll#>`); exact-identifier dupes removed; near-dupes (same shot, different mirror) kept as separate films but linked. Write `data/corpus/shot_map.json` (film → `{operation, shot, test_date?, roll}`; cross-reference `data/operations.json` and DOE/NV-209 for dates/yields where known).
4. **Licensing triage — create `docs/corpus-licensing.md`.** Buckets: (a) US Gov work → public domain, include (gov.doe.*, DOE/AEC/FCDA/DoD/LLNL-produced — LLNL operates for DOE/NNSA and released these films publicly in 2017); (b) explicit `licenseurl` → record and include only if PD/CC0/CC-BY-compatible; (c) third-party mirrors of (a) (`youtube-*`, folkscanomy) → include, rights unchanged by mirroring; (d) PeriscopeFilm/commercial stock, items with asserted non-PD terms, or unclear provenance → **exclude from v1**, list in an appendix with reason. Every `films_harvested.jsonl` row gets a `license_bucket` value; nothing in (d) advances past Phase 1.
5. **Curated additions to `data/films.json`:** add `gov.doe.0800014` ("Nuclear Test Film - Damage and Destruction") — the one missing DOE title (verified present on IA).

### Acceptance criteria
- `data/corpus/candidates.jsonl` ≥ 150 unique movie items; every row has a cached raw metadata file and a non-empty `license_bucket`.
- Dedupe report printed (unique films / shots / excluded); zero PeriscopeFilm rows without `license_bucket:"review-exclude"`.
- `docs/corpus-licensing.md` documents the rule set with one worked example per bucket.
- `npm run build` still green with `gov.doe.0800014` added (24 films).

### Risks / mitigations
- **IA search relevance drift / noisy T3** → T3 is opt-in triage; v1 dataset ships T0–T2 even if T3 stalls.
- **IA rate limiting during harvest** → 2 req/s cap, cache-first, retry with backoff; harvest is resumable by design.
- **Mis-scoped rights on contractor-produced films** → conservative bucket (d); note the assumption explicitly in DATASET.md later.

---

## Phase 1 — Pipeline hardening (batch, resumable, measurable)
**Depends on: Phase 0 manifest · Deliverable: one command runs N films unattended, kill-safe**

### Tasks

1. **Fix correctness bugs in `scripts/detect_detonations.py`** (small, surgical edits):
   - `find_video()`: glob `*.mp4|*.m4v|*.ogv|*.webm` (match the downloader's accept list).
   - `refine()`: use per-film temp dir (`CACHE/<id>/_refine`) instead of shared `CACHE/_refine` (unblocks parallelism).
   - Short-film sampling: change `every = max(4, min(12, round(dur/250)))` to `max(1 if dur < 120 else 4, min(12, round(dur/250)))` — LLNL shorts are 30–60 s and would otherwise get ~9 coarse frames.
   - Accept `--ia-id <identifier>` mode so films don't need to be in `data/films.json` first.
2. **Batch runner — create `scripts/detect_batch.py`.** Input: `data/corpus/films_harvested.jsonl` (or `data/films.json`). Per-film state machine persisted in `.cache/detonations/<key>/state.json` (`downloaded → scanned → detected → refined → sheeted → done`); every stage is skip-if-done and writes via tmp-file + atomic rename, so `kill -9` mid-run is safe and reruns are no-ops. Flags: `--workers N` (process pool; one CLIP model per worker), `--limit`, `--tier`, `--only-status failed`, `--keep-video/--delete-video` (default delete after analysis; disk budget), download concurrency cap 2 with exponential-backoff retries. Aggregates `.cache/detonations/_batch/summary.json` (per-stage timings, event counts, failures) and `_batch/failures.jsonl` (identifier, stage, stderr tail).
3. **Downloader extraction — create `scripts/ia_download.mjs`** (shared by batch runner and the old ingest script, or call its logic from Python via the metadata API + curl exactly as `ingest-detonations.mjs` does). Record chosen derivative `{name,size,md5}` into state.
4. **Provenance block.** Extend `detonations_clip.json` with: `pipeline_version` (git SHA), `model:"openai/clip-vit-base-patch32"`, `prompts_sha256`, thresholds, `scan_every_s`, source derivative `{name,size,md5}`, per-stage durations. This is what makes the dataset citable and reproducible.
5. **Reproducible env — create `scripts/requirements.txt`** (CPU torch, transformers, pillow, jsonschema — pinned) and a `scripts/README-detonations.md` quickstart (venv one-liner, already documented informally in the findings doc).
6. **Quality gate — create `scripts/validate_groundtruth.py` + `data/corpus/groundtruth.json`.** Hand-label 8–10 films spanning the hard modes already documented (faded color, B&W underwater, multi-shot compilation, title-card-heavy LLNL roll, no-detonation instrumentation roll) with expected event counts and ±30 s windows (3 films are already validated in the findings doc — transcribe those). Script computes precision/recall vs. `detonations_clip.json`; **every future prompt/threshold change must not regress this gate.**
7. **Benchmark pilot — run 10 films** (5 LLNL shorts, 5 DOE long) end-to-end; record per-stage timings and per-minute-of-video cost; write `docs/pipeline-benchmarks.md` with the extrapolation table (100 / 250 / 500 films: compute, GB down, GB scratch) and the review-load estimate.

### Acceptance criteria
- 10-film pilot completes with **zero manual steps** from manifest to `detonations_clip.json` + contact sheets.
- Kill the runner mid-film → rerun → bit-identical `detonations_clip.json` (determinism: eval-mode model, fixed prompts, deterministic ffmpeg frame selection).
- Ground-truth gate reports precision/recall; no regression vs. the 3 validated films in the findings doc.
- Benchmark doc lands; extrapolation confirms the full T0–T2 run is comfortably feasible on one machine.

### Risks / mitigations
- **torch/transformers drift breaks determinism across machines** → pinned requirements + provenance block; re-run ground-truth gate on any env change.
- **IA S3 throttling on bulk downloads** → cap 2 concurrent, `--retry 3` + backoff, cache-first; worst case the run takes longer, which is fine.
- **Old codecs fail in ffmpeg** → log to `failures.jsonl`; use a recent static ffmpeg; expect < 5% failures.
- **Parallel CLIP workers × model RAM** (~600 MB each) → default `--workers 2`, document RAM math.

---

## Phase 2 — Run at scale + human-review sampling protocol
**Mostly unattended compute + focused review sittings · Depends on: Phase 1 gate green**

### Tasks

1. **Staged execution:** T0 (23, sanity — must reproduce the 3 validated films) → T1+T2 (~85 films) → pause for review sample → adjust only via the Phase 1 gate → T3 triaged subset (optional stretch).
2. **Review pack generator — create `scripts/build_review_pack.py`.** Emits `review/index.html`: one row per film — annotated contact sheet, event table with scores, and `?start=` embed links. The contact sheet is the highest-leverage review artifact (per the findings doc): a person verifies a film at a glance.
3. **Sampling protocol (document in `docs/review-protocol.md`):**
   - **100% review** of films with **zero** detections where a detonation is expected (all LLNL shot films — a single-shot roll with no hit is suspicious; many will be true negatives: instrumentation, blast-effects-only, tower shots).
   - **100% review** of medium-confidence events (0.85 ≤ score < 0.95).
   - **10% random sample** of high-confidence events (≥ 0.95), stratified by tier.
   - Decisions logged to `data/corpus/review_log.csv` `(film, event_t, decision, reason_code, reviewer, date)`.
4. **Overrides, not edits — create `data/corpus/review_overrides.json`.** Confirmed FPs get removed and confirmed misses get added **only** through this file (with reason codes, e.g. `fp_bright_smoke`, `fp_radar`, `miss_faded_fireball`). Recurring FP classes are first fought at the source — add/tune negative prompts in `scripts/clip_classify.py` — gated by the ground-truth check. Overrides are applied by the dataset builder (Phase 3), never by editing output JSON.
5. **Shot-level rollup.** Using `data/corpus/shot_map.json`, group per-film events into canonical shot events (same shot seen by N cameras ⇒ N film-level events, 1 shot-level event with `films:[]`). This becomes a first-class part of the dataset.

### Acceptance criteria
- Every T0–T2 film ends `done` or in `failures.jsonl` with a documented reason; failure rate < 5%.
- Review log covers 100% of classes (a)+(b) and the 10% sample of (c); reviewed-event **precision ≥ 95%** after overrides; recall estimate from the ground-truth set reported in the protocol doc.
- Prompt-bank changes (if any) each pass the ground-truth gate and are recorded in the dataset changelog.
- Wall-clock reality check vs. `docs/pipeline-benchmarks.md`.

### Risks / mitigations
- **Reviewer fatigue / inconsistency** → 25-film sittings; fixed reason-code vocabulary; spot re-review 5% for agreement.
- **New FP classes in LLNL color scans** (sun glint on water, aircraft, clouds) → expected; the findings doc already names smoke/radar — handle via prompt iteration loop, never hand-deletion alone.
- **Mirrored items disappearing mid-run** (`youtube-*` items do change) → metadata + derivative md5 already cached/recorded; mark provenance; exclusion list if an item 404s.
- **Scope creep into T3** → T3 is explicitly stretch; the dataset is shippable on T0–T2.

---

## Phase 3 — Dataset publication (schema, versioning, DOI)
**Depends on: Phase 2 complete · Deliverable: citable, versioned, machine-readable release**

### Tasks

1. **Dataset builder — create `scripts/build_dataset.py`.** Merges per-film `detonations_clip.json` + `review_overrides.json` + `shot_map.json` → canonical outputs; validates against schema; exits non-zero on violation. (Wire as `npm run dataset:build` + `dataset:validate` in `package.json`.)
2. **Canonical files:**
   - `data/detonations.json` — repo-canonical dataset (what the site build consumes in Phase 4).
   - `dataset/` — the standalone release directory:
     - `dataset/detonations.json` — top block: `{dataset_version, generated_at, license:"CC0-1.0", pipeline:{git_sha, model, prompts_sha256, thresholds}, citation}`; `films[]` keyed by `ia_identifier` with `events[]{t, timecode, score, confidence, window, embed_at, review_status}`; `shots[]` rollup.
     - `dataset/detonations.csv` — flattened, one row per event (Excel/pandas friendly).
     - `dataset/schema.json` — JSON Schema for the above.
     - `dataset/DATASET.md` — datasheet (Gebru et al. "Datasheets for Datasets" structure: motivation, composition, collection process, cleaning, uses, distribution, maintenance) incl. the review protocol summary, precision/recall numbers, and the explicit note: **no video or frames redistributed — identifiers, timestamps, scores, and IA deep links only**.
     - `dataset/CHANGELOG.md`, `dataset/CITATION.cff`, `dataset/.zenodo.json`, `dataset/LICENSE` (CC0-1.0 for data; code remains MIT).
3. **Versioning policy** (document in DATASET.md): semver — MAJOR = schema change, MINOR = new films/events, PATCH = corrections; git tags `dataset-vX.Y.Z`; per-release assets `detonations.json.gz` + `detonations.csv`.
4. **DOI via Zenodo:** flip on the GitHub→Zenodo webhook for the repo, cut GitHub release `dataset-v1.0.0`, verify the archive + minted DOI (dry-run on Zenodo **sandbox** first). Add DOI badge + "Cite this dataset" block (concept DOI, resolves to latest version) to `README.md` and `dataset/DATASET.md`.
5. **Registry PRs (cheap discoverability):** add the dataset to awesome-public-datasets and relevant awesome lists; cross-link from `data/sources.md` and `/about/`.

### Acceptance criteria
- `dataset:validate` passes; `detonations.csv` row count = sum of events; every event has `review_status`.
- `CITATION.cff` passes `cffconvert --validate`; sandbox Zenodo dry-run archives cleanly; DOI minted on the real release and resolves.
- DATASET.md states: collection method, thresholds, prompt bank hash, review sampling protocol, known limitations (LLNL shorts may contain no detonation; same shot across films; T3 partial).

### Open decisions (flag to owner — pick before starting Phase 3)
- **Same repo vs. dedicated `ground-zero-detonations` repo.** Recommendation: same repo for v1 (solo-dev simplicity; Zenodo archives the whole repo, which is fine — the dataset is self-describing in `dataset/`). Move later if the dataset outgrows the site.
- **CC0 vs. CC-BY 4.0.** Recommendation: CC0 (maximize reuse; citation is requested via CITATION.cff convention anyway). CC-BY if formal attribution is a hard requirement.

### Risks / mitigations
- **Zenodo repo-permission/webhook friction** → sandbox first; fallback = manual upload of release tarball to Zenodo (same metadata, ~30 min).
- **Schema churn after DOI** → semver discipline; concept DOI means citations survive; breaking changes = MAJOR + changelog.

---

## Phase 4 — Site integration + launch
**Depends on: `data/detonations.json` from Phase 3 · Deliverable: live site + launch push**

### Tasks

1. **`lib/enrich.mjs`:** extend `enrichFilms(rawFilms, rawOps, detonations)` to join events by film id (keep it pure — detonations passed in as an argument; update `functions/api/*` call sites accordingly, preserving the one-source-of-truth rule).
2. **`scripts/build.mjs`:** read `data/detonations.json`; emit `public/data/detonations.json` snapshot; new routes: `/detonations/` (all events, filter by operation/confidence, each with `?start=` deep link) and per-film chapter lists; add both to `sitemap.xml`.
3. **`scripts/templates.mjs`:** film page — "▶ Jump to detonation" chapter links (`https://archive.org/embed/<ia>?start=<t-2>`, matching the pipeline's existing `embed_at` convention); home page stat ("N detonations pinpointed across M films"); `/about/` — dataset citation + DOI badge.
4. **API:** `functions/api/detonations.js` (serve the snapshot, reuse `functions/_lib/dataset.js` pattern) + include `detonations` in `functions/api/films/[slug].js`.
5. **Corpus growth (optional but recommended):** promote reviewed T2 films into `data/films.json` (schema already supports everything needed; shot-level LLNL rolls get `operation_id` + `test_name` from `shot_map.json`). Site grows 24 → ~100 films; rebuild and eyeball `/films/`, `/map/`, `/timeline/` for layout strain.
6. **Launch — draft `docs/launch-notes.md`:** README dataset section + DOI badge; HN / r/DataIsBeautiful / r/history post; IA item reviews on the `gov.doe.*` items linking the dataset (anyone can review IA items — legit, in-context discovery); LLNL public-affairs heads-up (they've amplified community uses of these films before); short screen-capture clip of a `?start=` deep link.

### Acceptance criteria
- `npm run build` green; `/detonations/` and film chapters render with 0 console errors; `/api/detonations` returns the snapshot; sitemap updated.
- Every `embed_at` link sampled in CI-ish spot check lands within ±5 s of a visible detonation (scripted check of a 20-event random sample against the review log).
- README shows DOI badge + citation; launch notes ready to paste.

### Risks / mitigations
- **100-film site growth hurts the curated feel** (empty `description`/`aftermath`) → film template already tolerates missing content; consider a "film roll" vs "feature film" badge using existing `yieldCategory`-style classification.
- **Deep-link rot if an IA item is removed** → events carry `ia_identifier`; a quarterly `scripts/check_links.mjs` (HEAD requests on `/metadata/<id>`) flags rot for the changelog.

---

## Sequencing

| Phase | Can parallelize? |
|---|---|
| 0 Discovery + licensing | — |
| 1 Hardening + benchmarks | partly overlaps Phase 0 tail |
| 2 Scale run + review | compute runs unattended; review in sittings |
| 3 Dataset + DOI | — |
| 4 Site + launch | can start once Phase 3 schema is frozen |

Hard gate between 1→2 (ground-truth gate green) and 2→3 (review coverage complete). Phases 0→1 and 3→4 have clean interfaces (manifest file; frozen schema), so two agents could work 0+1 while another preps the `dataset/` scaffolding.

## Cross-cutting risk register (top 5)
1. IA throttling/instability during bulk download — pacing + cache + resumability (Phase 1); worst case is elapsed time, not data loss.
2. New false-positive classes at scale — prompt-bank iteration gated by ground truth; overrides with reason codes (Phase 2); never hand-edit outputs.
3. Licensing ambiguity on non-DOE items — conservative bucket (d) exclusions; document assumption (Phase 0/3).
4. Non-determinism across envs — pinned deps, provenance block, determinism acceptance test (Phase 1).
5. Solo-dev bandwidth — T3 explicitly optional; dataset is shippable on T0–T2 (~85–110 films, well over today's 23); every phase produces a committable artifact so work can pause anywhere.
