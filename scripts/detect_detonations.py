#!/usr/bin/env python3
"""Local, offline detonation detector — the contact-sheet workflow, automated.

Pipeline (no API, CPU-only):
  1. sample frames from the cached IA video every few seconds (ffmpeg)
  2. score each with local CLIP (scripts/clip_classify.py)
  3. cluster sustained high-scoring runs into detonation events
  4. refine each event at 1 fps to pin the peak timestamp
  5. render an ANNOTATED contact sheet with detonations boxed + scored
  6. write detonations.json (timestamps + ?start= deep links)

Usage:
  scripts/detect_detonations.py <film_id> [<film_id> ...]   # uses .cache video
  scripts/detect_detonations.py --ia-id <identifier>        # no films.json entry needed
"""
import sys, os, json, glob, subprocess, math, time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
from clip_classify import score_batch, MODEL, PROMPTS_SHA256

ROOT = Path(__file__).parent.parent
CACHE = ROOT / ".cache/detonations"
THRESH = 0.85          # detonation-mass cutoff
KEEP_HIGH = 0.95       # single-frame keep
KEEP_MED = 0.90        # sustained-run keep
MERGE_WITHIN_S = 45
os.environ.setdefault("HF_HOME", str(ROOT / ".cache/hf"))


def git_sha():
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def find_video(film_id):
    # Match the downloader's accept list (scripts/ia_download.mjs).
    vids = []
    for ext in ("mp4", "m4v", "ogv", "webm"):
        vids += glob.glob(str(CACHE / film_id / f"*.{ext}"))
    vids = sorted(vids)
    if not vids:
        sys.exit(f"no cached video for {film_id}; run scripts/ia_download.mjs {film_id} first")
    return vids[0]


def duration(video):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", video],
        capture_output=True, text=True).stdout.strip()
    return float(out)


def sample(video, every_s, outdir, start=0, span=None):
    outdir.mkdir(parents=True, exist_ok=True)
    for f in outdir.glob("*.png"):
        f.unlink()
    args = ["ffmpeg", "-hide_banner", "-nostats"]
    if start:
        args += ["-ss", str(start)]
    if span:
        args += ["-t", str(span)]
    args += ["-i", video, "-vf", f"fps=1/{every_s},scale=200:-1",
             "-y", str(outdir / "f%05d.png")]
    subprocess.run(args, capture_output=True)
    frames = sorted(outdir.glob("f*.png"))
    # frame i (0-based) ≈ t = start + i*every_s
    return [(start + i * every_s, str(p)) for i, p in enumerate(frames)]


def cluster(scored, every_s):
    """Group sustained runs above threshold into events (tracking run length)."""
    events, cur = [], None
    gap = every_s * 2.5
    for t, path, s in scored:
        if s >= THRESH:
            if cur and t - cur["end"] <= gap:
                cur["end"] = t
                cur["n"] += 1
                if s > cur["peak_score"]:
                    cur["peak_score"], cur["peak_t"] = s, t
            else:
                if cur:
                    events.append(cur)
                cur = {"start": t, "end": t, "peak_t": t, "peak_score": s, "n": 1}
    if cur:
        events.append(cur)
    return events


def keep(ev):
    # A real detonation is either unmistakable (very high score) or sustained
    # across several seconds. One-frame mid-confidence hits (a sky cut, a plane
    # against cloud) are rejected.
    return ev["peak_score"] >= KEEP_HIGH or (ev["n"] >= 2 and ev["peak_score"] >= KEEP_MED)


def merge_near(events, within=MERGE_WITHIN_S):
    events = sorted(events, key=lambda e: e["t"])
    out = []
    for e in events:
        if out and e["t"] - out[-1]["t"] <= within:
            if e["score"] > out[-1]["score"]:
                out[-1] = e
        else:
            out.append(e)
    return out


def refine(video, ev, dur, film_id):
    """Re-sample the event window at 1 fps to pin the true peak second."""
    a = max(0, ev["start"] - 4)
    span = min(dur - a, (ev["end"] - ev["start"]) + 8)
    tmp = CACHE / film_id / "_refine"   # per-film: safe for parallel workers
    frames = sample(video, 1, tmp, start=a, span=span)
    scored = [(t, p, r["detonation_score"]) for (t, p), r in zip(frames, score_batch([p for _, p in frames]))]
    peak = max(scored, key=lambda x: x[2])
    return {"peak_t": peak[0], "peak_score": peak[2],
            "start": a, "end": a + span}


def annotate_sheet(scored, out, cols=18):
    n = len(scored)
    rows = math.ceil(n / cols)
    thumb = Image.open(scored[0][1])
    cw, ch = thumb.size
    pad = 2
    W, H = cols * (cw + pad) + pad, rows * (ch + pad) + pad
    sheet = Image.new("RGB", (W, H), (10, 10, 10))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None
    for i, (t, path, s) in enumerate(scored):
        r, c = divmod(i, cols)
        x, y = pad + c * (cw + pad), pad + r * (ch + pad)
        sheet.paste(Image.open(path), (x, y))
        if s >= THRESH:
            for w in range(3):
                draw.rectangle([x + w, y + w, x + cw - 1 - w, y + ch - 1 - w], outline=(255, 59, 31))
            tc = f"{int(t)//60:02d}:{int(t)%60:02d} {s:.2f}"
            draw.rectangle([x, y, x + cw, y + 12], fill=(255, 59, 31))
            if font:
                draw.text((x + 2, y + 1), tc, fill=(0, 0, 0), font=font)
    sheet.save(out)
    return out


def hms(s):
    s = int(round(s))
    return f"{s//3600:02d}:{(s%3600)//60:02d}:{s%60:02d}"


def run(film_id, ia_id, derivative=None):
    stages = {}
    video = find_video(film_id)
    dur = duration(video)
    # LLNL shorts are 30–60 s: with the old clamp they'd get ~9 coarse frames.
    every = max(1 if dur < 120 else 4, min(12, round(dur / 250)))
    print(f"\n● {film_id}  ({dur:.0f}s video, scan every {every}s)")

    t0 = time.time()
    frames = sample(video, every, CACHE / film_id / "frames")
    scored = [(t, p, r["detonation_score"]) for (t, p), r in zip(frames, score_batch([p for _, p in frames]))]
    hits = [s for s in scored if s[2] >= THRESH]
    stages["scan_s"] = round(time.time() - t0, 2)
    print(f"  scored {len(scored)} frames · {len(hits)} above {THRESH}")

    t1 = time.time()
    events = [e for e in cluster(scored, every) if keep(e)]
    out_events = []
    for ev in events:
        rf = refine(video, ev, dur, film_id)
        if rf["peak_score"] < THRESH:          # refinement debunked the coarse hit
            continue
        t = int(round(rf["peak_t"]))
        out_events.append({
            "t": t, "timecode": hms(t),
            "score": round(rf["peak_score"], 3),
            "confidence": "high" if rf["peak_score"] >= KEEP_HIGH else "medium",
            "window": [hms(ev["start"]), hms(ev["end"])],
            "embed_at": f"https://archive.org/embed/{ia_id}?start={max(0, t-2)}",
        })
    out_events = merge_near(out_events)
    stages["refine_s"] = round(time.time() - t1, 2)

    t2 = time.time()
    sheet = annotate_sheet(scored, CACHE / film_id / "annotated_contact.png")
    stages["sheet_s"] = round(time.time() - t2, 2)

    # Provenance: this block is what makes the dataset citable + reproducible.
    # Per-stage durations are deliberately NOT in this file: they are wall-clock
    # measurements and would break bit-identical reruns (the determinism gate).
    # The batch runner records them in .cache/detonations/<key>/state.json via
    # the <key>/stage_durations.json sidecar written here.
    result = {
        "film_id": film_id,
        "ia_identifier": ia_id,
        "scan_every_s": every,
        "detonations": out_events,
        "provenance": {
            "pipeline_version": git_sha(),
            "model": MODEL,
            "prompts_sha256": PROMPTS_SHA256,
            "thresholds": {"scan_cutoff": THRESH, "keep_high": KEEP_HIGH,
                           "keep_sustained": KEEP_MED, "merge_within_s": MERGE_WITHIN_S},
            "derivative": derivative,
        },
    }
    (CACHE / film_id / "detonations_clip.json").write_text(json.dumps(result, indent=2))
    (CACHE / film_id / "stage_durations.json").write_text(json.dumps(stages, indent=2))
    print(f"  → {len(out_events)} detonation event(s); sheet: {sheet.relative_to(ROOT)}")
    for e in out_events:
        print(f"     {e['timecode']}  score {e['score']}  {e['embed_at']}")
    return result


def main():
    films = {f["id"]: f for f in json.loads((ROOT / "data/films.json").read_text())}
    args = sys.argv[1:]
    if not args:
        sys.exit("pass one or more film ids, or --ia-id <identifier>")
    if args[0] == "--ia-id":
        # Analyze an IA identifier that isn't in data/films.json yet.
        # --key <k> pins the .cache/detonations/<k>/ workspace (used by
        # detect_batch.py, which keys state on the manifest slug).
        ia_id = args[1]
        key = ia_id
        if "--key" in args:
            key = args[args.index("--key") + 1]
        derivative = None
        state_p = CACHE / key / "state.json"
        if state_p.exists():
            try:
                derivative = json.loads(state_p.read_text()).get("derivative")
            except json.JSONDecodeError:
                pass
        run(key, ia_id, derivative=derivative)
        return
    for fid in args:
        if fid not in films:
            print(f"  ✘ unknown film {fid}")
            continue
        run(fid, films[fid]["ia_identifier"])


if __name__ == "__main__":
    main()
