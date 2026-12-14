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
1. **Coarse:** thumbnails or a 10-15 s sweep of the whole film.
2. **Fine:** 0.5-1 fps windows around each candidate; onsets pinned at 1 fps where possible.
3. **Verify:** frames at t-3, t, t+3 for the first-take detonations of Castle, Greenhouse,
   Tumbler-Snapper, Upshot-Knothole and Teapot only. This found and fixed four wrong onsets;
   the other 19 films were not re-checked this way.

There was **no independent cold re-derivation** of any film, so confidence values describe
how clearly the frames showed the event, not agreement between two looks.

## Known limits
- Markers sampled at 2 s are +/-1 s; markers noted "10 s rule" (first tile minus 8 s) can land up to 8 s early.
- Shots are rarely named on screen, so most markers describe what is visible and do not claim a shot name.
- `starfish-prime` is `needs_human` (instrumentation reel of high-altitude shots; clip identities unconfirmed).
- Several compilations replay the same burst; those are `take: replay` or `alt-angle`, but a replay
  that is actually a different shot cannot be told apart from frames alone.
