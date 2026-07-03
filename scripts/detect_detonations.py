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
"""
import sys, os, json, glob, subprocess, math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
from clip_classify import score_batch

ROOT = Path(__file__).parent.parent
CACHE = ROOT / ".cache/detonations"
THRESH = 0.85          # detonation-mass cutoff
os.environ.setdefault("HF_HOME", str(ROOT / ".cache/hf"))


def find_video(film_id):
    vids = sorted(glob.glob(str(CACHE / film_id / "*.mp4")))
    if not vids:
        sys.exit(f"no cached video for {film_id}; run scripts/ingest-detonations.mjs {film_id} first")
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
    return ev["peak_score"] >= 0.95 or (ev["n"] >= 2 and ev["peak_score"] >= 0.90)


def merge_near(events, within=45):
    events = sorted(events, key=lambda e: e["t"])
    out = []
    for e in events:
        if out and e["t"] - out[-1]["t"] <= within:
            if e["score"] > out[-1]["score"]:
                out[-1] = e
        else:
            out.append(e)
    return out


def refine(video, ev, dur):
    """Re-sample the event window at 1 fps to pin the true peak second."""
    a = max(0, ev["start"] - 4)
    span = min(dur - a, (ev["end"] - ev["start"]) + 8)
    tmp = CACHE / "_refine"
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


def run(film_id, ia_id):
    video = find_video(film_id)
    dur = duration(video)
    every = max(4, min(12, round(dur / 250)))
    print(f"\n● {film_id}  ({dur:.0f}s video, scan every {every}s)")

    frames = sample(video, every, CACHE / film_id / "frames")
    scored = [(t, p, r["detonation_score"]) for (t, p), r in zip(frames, score_batch([p for _, p in frames]))]
    hits = [s for s in scored if s[2] >= THRESH]
    print(f"  scored {len(scored)} frames · {len(hits)} above {THRESH}")

    events = [e for e in cluster(scored, every) if keep(e)]
    out_events = []
    for ev in events:
        rf = refine(video, ev, dur)
        if rf["peak_score"] < THRESH:          # refinement debunked the coarse hit
            continue
        t = int(round(rf["peak_t"]))
        out_events.append({
            "t": t, "timecode": hms(t),
            "score": round(rf["peak_score"], 3),
            "confidence": "high" if rf["peak_score"] >= 0.95 else "medium",
            "window": [hms(ev["start"]), hms(ev["end"])],
            "embed_at": f"https://archive.org/embed/{ia_id}?start={max(0, t-2)}",
        })
    out_events = merge_near(out_events)

    sheet = annotate_sheet(scored, CACHE / film_id / "annotated_contact.png")
    result = {"film_id": film_id, "ia_identifier": ia_id, "scan_every_s": every,
              "detonations": out_events}
    (CACHE / film_id / "detonations_clip.json").write_text(json.dumps(result, indent=2))
    print(f"  → {len(out_events)} detonation event(s); sheet: {sheet.relative_to(ROOT)}")
    for e in out_events:
        print(f"     {e['timecode']}  score {e['score']}  {e['embed_at']}")
    return result


def main():
    films = {f["id"]: f for f in json.loads((ROOT / "data/films.json").read_text())}
    ids = sys.argv[1:]
    if not ids:
        sys.exit("pass one or more film ids")
    for fid in ids:
        if fid not in films:
            print(f"  ✘ unknown film {fid}")
            continue
        run(fid, films[fid]["ia_identifier"])


if __name__ == "__main__":
    main()
