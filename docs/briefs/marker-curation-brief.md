# Brief: curate verified detonation markers for Ground Zero

**For:** an autonomous, vision-capable coding agent (you look at the images yourself — no vision API, no CLIP, no other model in the loop).
**Repo:** `michaelcolenso/ground-zero` · **Live:** https://ground-zero-bjc.pages.dev (Cloudflare Pages, manual deploy)
**Written:** 2026-12-01 · **Supersedes the approach in:** `docs/hermes-vps-handoff.md` and `ground-zero-corpus-dataset.md` (see §2)

---

## 0. Mission, in one paragraph

Ground Zero is a static site that gives each declassified U.S. atmospheric nuclear test film on the Internet Archive (IA) a proper page. Most of these films are 15–75 minutes long and the detonation is a few seconds, buried after long stretches of talking heads, instrument dials and animation. **Your job is to watch the films — by looking at frames — and record where the detonations are, as small hand-verifiable markers** (`{t, kind, label}`), then make the film pages use them: a chapter list, "Jump to the blast", and a player that actually seeks there. The markers are *curated data checked into the repo*, reviewed by you in several independent passes, not the output of a detection pipeline.

## 1. What you are inheriting (verified facts)

### 1.1 The site
- `data/films.json` — **24 curated films** (the site's actual film pages). `data/operations.json` — 16 operations.
- `lib/enrich.mjs` — single source of derived fields; used by **both** `scripts/build.mjs` (static build) and `functions/_lib/dataset.js` (API). Keep that property.
- `scripts/templates.mjs` — all HTML. `src/static/{css,js}/` — assets. Build: `node scripts/build.mjs` → `public/` (48 pages today). No runtime deps; keep it that way.
- Design: dark, amber-on-black, terminal; **tone is sober — no jokes, never sanitize the human cost.** Labels you write must follow that tone.
- Production currently runs `master` as of `5e1004f`. `/detonations/` is live but empty ("No detections published yet") because `data/detonations.json` is a placeholder (0 films, 0 events).

### 1.2 What already exists for this problem (and why it is being replaced)
A CLIP-based pipeline was merged: `scripts/detect_detonations.py`, `clip_classify.py`, `detect_batch.py`, `build_dataset.py`, `validate_groundtruth.py`, `build_review_pack.py`, plus `dataset/` (CC0 datasheet, schema, Zenodo metadata) and `data/detonations.json`. It has **never run over real films in this repo**. Reasons to replace it rather than run it:
1. Its prompts were tuned on three films (Ivy Mike, Sandstone, Crossroads) and those same three were then used as the "ground truth" gate. That is in-sample; the gate catches regressions, not inaccuracy.
2. Zero-shot CLIP gives a *peak score time*, not the moment a viewer wants to land (the start of the blast shot), and it needs a heavy review protocol to be trustworthy.
3. A vision-capable agent reading labelled contact sheets is more accurate, and produces captions for free.
4. The dataset/Zenodo/DOI machinery is research-project scope for what is a gallery feature. Defer it.

**Do not delete the old pipeline as part of the main work.** Retire it in a separate, final PR (§9).

### 1.3 IA facts you can rely on (all tested 2026-12-01 from the build sandbox)
| Fact | Detail |
|---|---|
| Free server-side thumbnails | Every item has `Thumbnail` files in its metadata listing: `https://archive.org/download/<id>/<id>.thumbs/<id>_<NNNNNN>.jpg`, **160×110 px**. **`NNNNNN` is the timestamp in seconds** (`_003300.jpg` = 55:00). Spacing is **not constant**: `gov.doe.*` ≈ 60 s (`1,60,120,…`); `youtube-*` mirrors jitter (`1,177,235,299…`, or ~30 s on a 450 s film). **Parse the number from each filename; never assume a cadence.** |
| Range requests | `https://archive.org/download/<id>/<derivative>` answers `206 Partial Content` + `Content-Range`. |
| Remote seek | `ffmpeg -ss T -i <URL> …` pulls just what it needs, **no download**. Measured on the 276 MB Ivy Mike mp4: one frame at 3386 s in **1.8 s**; a 20 s window at 1 fps in **5.2 s**. |
| Derivative names vary | `gov.doe.*` → `<id>_512kb.mp4`; mirrors → `<ytid>.mp4` etc. Take the name from `data/corpus/films_harvested.jsonl` (`derivative.name`) or the item's metadata. 4 curated films are **not** in the harvest manifest (`operation-cue`, `atomic-bomb-blast-effects`, `starfish-prime`, `atomic-explosion-five-bombs`) — read their metadata directly. |
| Ogg derivative | Many items also have `.ogv` (Theora). Useful for headless-Chromium tests (see §8.3), since Playwright's Chromium cannot decode H.264. |
| Pacing | Be polite: ≤ 2 requests/s, identify with a generic User-Agent, cache everything under `.cache/` (gitignored). |

### 1.4 IA embed deep links — **confirmed by the user (2026-12-01)**
`https://archive.org/embed/gov.doe.0800012?start=3305` started playback at the right timestamp in a normal browser. (An automated headless-Chromium probe was inconclusive — it never rendered a `<video>` — so this is a one-browser, one-item manual observation. Treat `?start=` as working, but keep a cheap regression check in mind: spot-check one deep link from each batch you publish.) What this does **not** tell you: whether the iframe can be re-seeked in place. Changing the iframe's `src` to a new `?start=` reloads the player, which is acceptable for chapter navigation.

## 2. Principles (read these before the details)

1. **Markers are data.** Small, human-readable, reviewable in a PR diff. Detector-like machinery is optional scaffolding, not the product.
2. **You are the detector and the reviewer, so be adversarial with yourself.** Every marker gets looked at in more than one independent pass (§7). Disagreement is information — record it, don't smooth it.
3. **Read timecodes, never compute them.** Burn the timestamp into every tile. Never derive a time from "tile #17 × 60 s".
4. **Say what you don't know.** `confidence` and `needs_human` are first-class. A film honestly marked "no detonation visible" beats a fabricated marker.
5. **Prior results are hints, never truth** (§7.6). Don't tune to them.
6. **Scope discipline.** Most value is in the 24 curated films; everything else is optional (§3).

## 3. Scope and priority

Measured from `data/corpus/films_harvested.jsonl` (97 films, 19.6 h): **50 films are ≥ 180 s and hold 19.0 h; the other 47 are short rolls totalling 0.6 h.** (An earlier estimate of "~25 films" was wrong — don't repeat it.)

| Tier | Films | Do |
|---|---|---|
| **P0** | The **24 curated films** in `data/films.json` (~10.5 h across the 20 with known runtime) | Full protocol. This is the deliverable. |
| **P1** | Harvested films ≥ 180 s that are **not** curated and **would get a site page** | Only if the user adds them to `films.json` first. Otherwise skip. |
| **P2** | The 47 films < 180 s | **No markers.** The whole film *is* the shot; they matter for shot pages, which already work from `data/corpus/shot_map.json` with no ML. |

**Exclude / flag, don't mark:** the harvest let a few non-test items through. At minimum `youtube-2tfh6OUUYUw` ("Author of 'The Martian' thrills Lab employees", 2,874 s) and `youtube-pWpqGKUG5yY` ("Weapon physicist declassifies rescued nuclear test", 190 s) are not test films. Look at any ≥ 180 s item before spending effort and list non-test items in your PR description for the user to decide; never delete them yourself.

Rough effort for P0 (estimate): ~630 coarse tiles (~32 sheets of 20), ~100 fine-pass sheets, a few hundred verification frames. Work film by film, commit per film or per small batch.

## 4. Marker semantics (the contract)

A **marker** is a moment a viewer would want to jump to.

```jsonc
{ "t": 3386,                 // integer seconds from film start — see rule below
  "kind": "cloud",           // enum below
  "take": "first",           // "first" | "replay" | "alt-angle"
  "label": "Mike — mushroom cloud, full height",   // sober, factual, ≤ 80 chars
  "confidence": "high",      // "high" | "medium" | "low"
  "evidence": "Frames 3384/3386/3390 show the stem and cap; 3380 shows the fireball dome." }
```

**`kind`**
| kind | meaning |
|---|---|
| `countdown` | clock leader, on-screen count, or narrated count-in leading to a shot |
| `detonation` | the **first visible burst**: flash, white-out, or first frame of the fireball |
| `cloud` | the fireball/mushroom/column developed enough to read (includes underwater spray column, surface dome) |
| `shockwave` | blast wave/condensation/dust front visibly crossing terrain or water |
| `effects` | blast effects on structures, vehicles, ships, mannequins (the footage behind *Operation Cue*, *Damage and Destruction*) |

**Rules for `t`:** the **first second at which a viewer sees the event** — a cut *into* the burst, or the first overexposed frame — not the brightest frame and not the end. If the event is a shot, `t` is the shot's first frame. The site seeks to `max(0, t − 2)` so the viewer gets a beat of lead-in.

**`take`:** documentaries replay the same shot from several angles and in slow motion. The first appearance of a shot is `first`; later appearances of the same burst are `replay` (same angle) or `alt-angle`. This lets the UI show one clean chapter per shot and offer the rest as "more angles".

**What is *not* a marker:** bright sky, aircraft, ships, desert, title cards, "Test ABLE"-style cards (these *help you* locate a shot but aren't one), diagrams/animations ("LIQUID HYDROGEN"), talking heads, instrument dials, scientists, film leaders, fades-to-white at reel changes, smoke from small fires, and yield cards ("10,000 KT"). Observed false lures: sky and cloud cut-aways, an animated cutaway diagram, bright ship-smoke frames, radar-scope frames.

**Per-film record** (`data/markers.json` — §5): zero markers is a valid, *reviewed* answer.

## 5. Data model

New file **`data/markers.json`** (hand-curated, checked in):

```jsonc
{
  "schema": 1,
  "generated_by": "vision-agent curation, see docs/briefs/marker-curation-brief.md",
  "films": {
    "<film id from films.json>": {
      "ia_identifier": "gov.doe.0800012",
      "runtime_s": 3814,
      "status": "reviewed",              // "todo" | "reviewed" | "needs_human" | "excluded"
      "reviewed_on": "2026-12-01",
      "passes": ["coarse", "fine", "verify", "cold-recheck"],
      "notes": "Long talking-head build-up; detonation sequence starts ~55:00.",
      "markers": [ /* marker objects from §4, sorted by t */ ]
    }
  }
}
```

Invariants (enforce with a validator, §6.2): film ids exist in `films.json` and `ia_identifier` matches; `0 ≤ t ≤ runtime_s`; markers sorted; `kind`/`take`/`confidence`/`status` in their enums; `label` non-empty and ≤ 80 chars; `status:"reviewed"` requires non-empty `passes` and either ≥ 1 marker or a `notes` string explaining why none; every `confidence:"low"` film must have `status:"needs_human"`; no duplicate `(t, kind)` within a film.

Working files (never committed) live in `.cache/markers/<film_id>/`: thumbnails, sheets, windows, frames, `notes.md` (your running observations). Keep `notes.md`; it is how you avoid re-viewing.

## 6. Procedure

### Step 0 — Player design (resolved: build on the IA embed)
**Decision:** use the **IA iframe with `?start=`** (`https://archive.org/embed/<id>?start=<max(0,t-2)>`) as the player. The user confirmed it seeks correctly (§1.4). It needs no hot-linking of video files and keeps IA's own player, captions and controls. Chapter links/buttons navigate by setting the iframe's `src` to the new `?start=` value (it reloads the player; fine). Make the first chapter link and "Jump to the blast" work without JavaScript by also rendering them as plain `<a href="…/embed/<id>?start=…" target="player">` links targeting the iframe's `name`.

**Optional enhancement, only if cheap:** a native `<video src="…/<derivative>#t=<s>">` mode that seeks in place via `currentTime`. Do not build it unless the iframe reload feels poor; if you do, test fragment seeking headlessly against the **`.ogv`** derivative (Theora decodes in Playwright's Chromium; H.264 does not) and state that limitation rather than claiming mp4 playback was tested.

Whatever you cannot observe, **say so in the PR**. If you have a browser tool that can render the IA embed, spot-check one deep link per batch; if you can't, list the links you'd want the user to click.

### Step 1 — Tooling (small, in `tools/markers/`, Node or Python, no new runtime deps for the site)
Build only what you need:
1. `thumbs <ia_id>` — list metadata, keep `Thumbnail` files, parse seconds from filenames, download to `.cache/markers/<id>/thumbs/`.
2. `sheet <frames…> --out sheet.png` — Pillow; **burn the timecode (`HH:MM:SS`) into the corner of every tile in a high-contrast box** (e.g. black text on amber). Defaults: 5 columns × 4 rows (20 tiles), 320 px wide tiles → ~1650 px wide. Larger sheets get downscaled by the viewer and tiles become unreadable (a 3638×2738 sheet was shown at 2000 px wide). Prefer more, smaller-count sheets.
3. `window <url> <start> <end> --fps N --out dir` — ffmpeg remote seek; exact command:
   `ffmpeg -hide_banner -loglevel error -ss <start> -t <len> -i <URL> -vf "fps=<N>,scale=320:-1" -y dir/w_%03d.png` (timestamps = `start + (i-1)/N`; **write them into a sidecar file and let `sheet` read it** — do not recompute by eye).
4. `frame <url> <t…> --width 640` — single full-res frames for verification (`-ss <t> -frames:v 1`).
5. `validate` — the §5 invariants; wire as `npm run markers:validate`.
Everything idempotent, cache-first, ≤ 2 requests/s.

### Step 2 — Per-film protocol (P0, in order of how much the film matters to the site: Ivy, Castle, Crossroads, Sandstone set, then the rest)

**Pass A — coarse (free, no video fetched).** Build sheets from IA's thumbnails. Look at every sheet. Produce **candidate windows**: ranges likely to contain a shot. Typical lures that *locate* shots: a title card ("Test ABLE"), a countdown clock, aircraft overhead, instrument dials, then a burst. Windows should be generous (±90 s around a hit). Write them to `notes.md`. Note also what the film is (compilation vs single shot) — it predicts how many markers to expect.

**Pass B — fine.** For each window, pull frames at **1 fps** (use 2 fps for a flash you can't catch) with `window`, build labelled sheets, and find: the `countdown` start (if any), the **first burst frame**, and the cut that starts the developed cloud. Prefer the cut boundary. Note replays inside the window.

**Pass C — verify each proposed marker.** Pull **full-res frames at t−10, t−3, t, t+3, t+10** and view them together. Confirm that something visibly changes at `t` in the way the `kind` claims, that `t` is not a replay of an earlier one, and that the frame at `t−3` does *not* already show the event (otherwise `t` is late). Adjust `t` and re-verify. Record the frame times you actually inspected in `evidence`.

**Pass D — cold re-check (independent look).** After finishing a batch, return to ≥ 20% of films (always include any `medium`/`low` marker and any film with a surprising count) **without opening your earlier notes first**: re-derive the markers from the sheets, then compare. If your two answers differ by > 5 s or disagree on count/kind, keep the more conservative marker, downgrade `confidence`, and set `status: "needs_human"` if you cannot resolve it with a third look.

**Stop rules.** If Pass A + B finds no burst, record `markers: []`, `status:"reviewed"`, and *why* (e.g. "effects and aftermath only; Operation Cue mock-suburb damage footage"). If you are looking at the same footage for the third time without new information, stop and mark `needs_human`.

### Step 3 — Cross-checks before you call a film done
- Count plausibility against the film's own metadata: Sandstone's operation has 3 shots (X-Ray, Yoke, Zebra); many films show each shot several times (`take`). A film titled for one shot with 9 `first` markers is wrong.
- Chronology: shots in a compilation are usually ordered by the operation's shot order; a different order is suspicious, not impossible.
- Yield sanity: *Mike* is a surface burst with a huge fireball; *Baker* (Crossroads) is a **water column** with no flash; Wigwam is deep underwater (spray dome); *Starfish Prime* is high-altitude (an aurora-like glow, not a mushroom). Use the film's `yield_kt`/`weapon` fields to sanity-check `kind`.

## 7. How to look at images well (you are the instrument)

### 7.1 What a detonation looks like in these prints
Prints are faded, grainy, sometimes monochrome, and compression flattens brightness — **a fireball often does not saturate to white** (Ivy Mike's brightest frame never got that bright). Cues, in order of reliability: (1) abrupt change of the whole frame's exposure between adjacent frames; (2) a rounded luminous mass with irregular edge; (3) a rising column with a cap, or a cauliflower texture; (4) a white vertical spray column and a flattened skirt of mist at the base (underwater); (5) a thin bright ring/dust front moving across terrain; (6) an orange/red wash over the entire frame, from a camera near the burst.

### 7.2 Confounders to rule out explicitly
Cloud decks seen from aircraft; sunlit sky; foam and glare on water; film leaders and reel fades; yield/diagram cards; instrumented bunkers; multiple exposures; **replays** (the same burst shown again from a different camera or in slow motion).

### 7.3 Habits that prevent errors
- One film at a time; finish its notes before moving on.
- View sheets at the size you generated them; if a tile is ambiguous, pull a full-res frame — don't guess.
- Write what you *see* ("rounded bright mass, upper third of frame, ragged edge"), then the interpretation. Interpretation-only notes are how mistakes slip through.
- If two nearby frames disagree, you probably have a cut; take the first frame after the cut.

### 7.4 Budget and pacing
Image reads are the expensive operation. Per film aim for: ≤ 3 coarse sheets for a typical 20–40 min film, ≤ 2 fine sheets per window, 1 verify sheet per marker. Don't sample at 4 fps "to be safe"; sample finer *where a window already exists*.

### 7.5 Compilations vs single shots
Compilation films (Sandstone, Castle, Redwing, Upshot-Knothole) contain several shots, each with run-up, burst, cloud, effects. Marker density there is high; chapter lists should read as a shot list.

### 7.6 Calibration — hints, not ground truth
From an earlier manual look at a 4-second-grid sheet of Ivy Mike (`gov.doe.0800012`, 3,814 s): mushroom-cloud frames appear from roughly **3300 s**, a large orange fireball/dome from roughly **3380–3396 s**, and a "10,000 KT" yield card follows (~3490 s). The 55–57 min region is where the detonation sequence is; nearly everything before ~55:00 is briefing, instruments, and animation. Sandstone (`gov.doe.0800003`) shows several distinct bursts in its last ~4 minutes; Crossroads (`gov.doe.0800002`) shows the **Able airburst cloud** from ~10 to 16 min and **Baker's water column** around ~27–28 min. **Re-derive all of it from scratch**; do not copy these times into the data file, and do not adjust your method to reproduce them. If your independent result disagrees, trust the pass-D discipline, and describe the disagreement in the PR.

## 8. Site integration (do after enough films are done to exercise it — start with ~5)

1. **`lib/enrich.mjs`:** read `data/markers.json` (optional, like the old dataset); attach `markers`, `marker_count`, `first_marker_t`, `chapters` (markers with `take:"first"`, grouped so replays attach to their parent shot). Keep one code path for build and API (`functions/_lib/dataset.js` imports the JSON the same way).
2. **Film page (`scripts/templates.mjs`):**
   - Player per Step 0; chapter list under it, each a button/link with a `HH:MM:SS` label and the sober `label`; "Jump to the blast" = first `detonation` marker.
   - `take:"replay"/"alt-angle"` collapsed under their shot ("2 more angles").
   - Films with no markers show nothing new — no empty section.
   - JSON-LD: replace the current `VideoObject` + `seekToAction` with `VideoObject` containing `hasPart` → `Clip` entries (`name`, `startOffset`, `url`) built from chapters.
   - A short, plain disclosure line: markers were located by a vision-capable AI agent and reviewed in multiple passes; link to this brief or the About page. Don't overclaim "verified by humans".
3. **Replace `/detonations/` index** (currently an empty placeholder) with a **Shots** index built from `shot_map.json` + markers, or remove it and its nav link. Keep `/shots/<slug>/` pages: they already group camera rolls of the same shot; add marker links where available.
4. **API:** `/api/films` and `/api/films/<slug>` include `markers`. Add `/api/markers`.
5. **Home/stats:** replace "detonations" counters that depend on the old dataset with marker-derived ones, only when real data exists.
6. Keep `node scripts/build.mjs` green and dependency-free; sitemap includes any new pages; mobile layout (down to 320 px) and `prefers-reduced-motion` respected; keyboard-reachable chapter controls.

### 8.3 Player testing tip
To test media-fragment seeking headlessly, use the **`.ogv`** derivative in Playwright's Chromium (open codecs) and assert `video.currentTime ≈ start` after `loadedmetadata`. H.264 mp4 will not decode there; say that limitation explicitly rather than claiming mp4 playback was tested.

## 9. Deliverables and PR plan (draft PRs, branch names `claude/…`, never push to `master`)

1. **PR 1 — tooling:** `tools/markers/`, `npm run markers:validate`, and a short `docs/markers-method.md`.
2. **PR 2…n — data in batches:** e.g. (Ivy, Castle, Crossroads) → Sandstone set (6 films) → Nevada compilations → rest. Each PR: the `markers.json` diff, a table of films/markers/confidence, any `needs_human` items, any non-test items found in the harvest, and a few embedded evidence sheets *described in text* (the PR can't carry images from `.cache/`).
3. **PR — site integration** (§8) once ≥ 5 films have markers, so the UI is exercised on real data.
4. **Final PR — retire the CLIP pipeline:** remove `detect_detonations.py`, `clip_classify.py`, `detect_batch.py`, `build_dataset.py`, `validate_groundtruth.py`, `build_review_pack.py`, `dataset/`, `data/detonations.json`, the related `npm` scripts, `docs/hermes-vps-handoff.md`, and `ground-zero-corpus-dataset.md` (or move to `docs/archive/`). **Keep** `ia_corpus_search.mjs`, `ia_harvest.mjs`, `ia_download.mjs`, `data/corpus/*` (licensing, `shot_map.json`) and `docs/corpus-licensing.md`. Update `docs/implementation-status.md`.

Do **not** deploy. Deployment is the user's decision.

## 10. Definition of done

- [ ] Player uses the IA embed `?start=` (confirmed by the user, §1.4); chapter navigation works, with a no-JS link fallback.
- [ ] `data/markers.json` covers all 24 curated films; each is `reviewed`, `needs_human`, or `excluded` (none `todo`).
- [ ] `npm run markers:validate` and `node scripts/build.mjs` pass.
- [ ] Pass D (cold re-check) done on ≥ 20% of films; disagreements recorded.
- [ ] Film pages show chapters and a working "Jump to the blast" that opens the IA embed at `t − 2`.
- [ ] `/detonations/` empty placeholder replaced or removed; no page on the site claims data that doesn't exist.
- [ ] Non-test items in the harvest listed for the user.
- [ ] Old pipeline retired in its own PR (or the user has said to keep it).
- [ ] PR descriptions state clearly: *vision-agent markers, multiple self-review passes, not human-reviewed* — plus the list of `needs_human` items.

## 11. Guardrails

- **Licensing:** only analyze films whose `license_bucket` is not `review-exclude` (see `docs/corpus-licensing.md`). Do not redistribute video; hot-link IA. If you download video for convenience, keep it under `.cache/` and delete it.
- **Secrets:** none are needed. Don't add any. Don't commit `.cache/`, sheets, frames or thumbnails.
- **Honesty:** never mark `confidence:"high"` for something seen in one frame; never fill a gap with the "hint" times in §7.6; never describe untested playback as working.
- **Tone:** labels and notes are factual and restrained. Don't add humor; don't minimize casualties or contamination where a film's `aftermath` text mentions them.
- **Repo mechanics:** branch off `master`; one logical change per PR; commit messages end with the attribution trailers the environment specifies. GitHub's built-in MCP tools may be retired in your environment — if `gh` is available use `gh api` (REST); GraphQL-backed `gh` subcommands may fail. Files under `.github/workflows/` generally cannot be pushed by an automated session (token lacks `workflow` scope) — don't try.

## 12. Open questions to raise with the user (don't block on them)

1. ~~Does the IA embed honor `?start=`?~~ **Answered: yes** (user, 2026-12-01).
2. Should P1 films (non-curated harvest items ≥ 180 s) get film pages? If yes, they need `films.json` entries first.
3. Do they still want the citable CC0 dataset + DOI later? If so, it can be generated *from* `markers.json`; it is not a blocker.
4. Preferred disclosure wording on film pages for agent-located markers.

## Appendix A — P0 film list (from `data/films.json`; runtime from the harvest manifest where known)

| id | IA identifier | runtime |
|---|---|---|
| ivy-mike | gov.doe.0800012 | 3814 s |
| ranger-buster | gov.doe.0800010 | 4595 s |
| tumbler-snapper | gov.doe.0800011 | 2883 s |
| crossroads-able | gov.doe.0800002 | 2552 s |
| sandstone-navy | gov.doe.0800008 | 2492 s |
| wigwam | gov.doe.0800018 | 2222 s |
| upshot-knothole | gov.doe.0800015 | 2162 s |
| teapot | gov.doe.0800017 | 1892 s |
| sandstone-usaf | gov.doe.0800005 | 1832 s |
| redwing | gov.doe.0800019 | 1622 s |
| nuclear-testing-review | gov.doe.0800000 | 1531 s |
| greenhouse | gov.doe.0800009 | 1351 s |
| castle | gov.doe.0800013 | 1261 s |
| sandstone-general | gov.doe.0800003 | 1231 s |
| sandstone-army | gov.doe.0800006 | 1231 s |
| upshot-knothole-52 | gov.doe.0800016 | 1171 s |
| sandstone-blast | gov.doe.0800007 | 1111 s |
| damage-and-destruction | gov.doe.0800014 | 1081 s |
| sandstone-ecg | gov.doe.0800004 | 991 s |
| trinity-shot | gov.doe.0800001 | 721 s |
| operation-cue | CEP_00_071 | unknown — read metadata |
| atomic-bomb-blast-effects | 0707_Atomic_Bomb_Blast_Effects | unknown — read metadata |
| starfish-prime | StarfishPrimeInterimReportByCommanderJTF8 | unknown — read metadata |
| atomic-explosion-five-bombs | AtomicExplosionTheStoryOfFiveAtomicBombs | unknown — read metadata |

## Appendix B — copyable snippets

```bash
# list an item's thumbnails (seconds parsed from filenames)
curl -s https://archive.org/metadata/<id> | node -e "let d='';process.stdin.on('data',c=>d+=c).on('end',()=>{
  const f=JSON.parse(d).files.filter(x=>x.format==='Thumbnail');
  console.log(f.map(x=>+x.name.match(/_(\d+)\.jpg/)[1]).sort((a,b)=>a-b).join(' '))})"

# one full-res frame straight from the remote derivative (no download)
ffmpeg -hide_banner -loglevel error -ss 3386 -i "https://archive.org/download/gov.doe.0800012/gov.doe.0800012_512kb.mp4" \
  -frames:v 1 -vf scale=640:-1 -y frame_3386.png

# 20 s window at 1 fps (≈ 5 s wall time measured)
ffmpeg -hide_banner -loglevel error -ss 3370 -t 20 -i "<URL>" -vf "fps=1,scale=320:-1" -y w_%03d.png
```
