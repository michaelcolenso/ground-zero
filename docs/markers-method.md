# How the markers were made

`data/markers.json` holds hand-reviewed detonation markers for the 24 curated films
(`{t, kind, take, label, confidence, evidence}`; contract in
`docs/briefs/marker-curation-brief.md`). They were located by a vision-capable AI
agent looking at labelled contact sheets, not by a detector. They have **not** been
reviewed by a person.

## Tooling (`tools/markers/mk.py`)
- `meta`, `thumbs`, `tsheet`: Internet Archive's own 160x110 thumbnails as a free coarse sheet.
- `window FILM A B --fps F`: frames straight from the remote derivative (ffmpeg seek, no download).
  Tile labels come from each frame's real timestamp (ffmpeg `showinfo`), not `start + i/fps`;
  the first version computed them and drifted by up to a second at low fps.
- `frames FILM T...`: exact-second frames. `put`, `validate`: write and check the data file.
- Needs Pillow and ffmpeg: `python3 -m venv .venv && .venv/bin/pip install pillow`; `npm run markers:validate`.

## Passes actually done
1. **coarse:** IA thumbnails or a 10-15 s sweep of the whole film, to find candidate regions.
2. **fine:** 0.5-1 fps windows around candidates; every marker's onset was then pinned to the second at
   1 fps (`tools/markers/mk.py ranges` puts T-2..T+10 on one row), except the five Starfish Prime
   markers listed below.
3. **spot-check-first-detonations** (Castle, Greenhouse, Tumbler-Snapper, Upshot-Knothole, Teapot only):
   frames at t-3, t and t+3 for each first-take detonation. This is smaller than the brief's `verify`
   pass (t-10..t+10 for every marker), so it is named differently.

There was **no independent cold re-derivation** of any film, so confidence values describe how clearly
the frames showed the event, not agreement between two looks. The `passes` field in the data lists only
what was done for that film.

## Known limits
- Some cloud and effects markers were read from 2 s windows, so they are +/-1 s. Discovery on the long reels was a 10-15 s sweep, so a very brief event between sweep tiles could have been missed.
- Shots are rarely named on screen, so most markers describe what is visible and do not claim a shot name.
- `starfish-prime` is `needs_human`: its five markers at 36:22, 50:52, 63:37, 65:52 and 67:37 are still estimated (first sweep tile minus 8 s) and may be up to 15 s off. The film is an instrumentation reel of high-altitude shots whose clip identities are unconfirmed.
- Several compilations replay the same burst; those are `take: replay` or `alt-angle`, but a replay
  that is actually a different shot cannot be told apart from frames alone.
