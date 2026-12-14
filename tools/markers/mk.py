#!/usr/bin/env python3
"""Marker-curation helper for Ground Zero (see docs/briefs/marker-curation-brief.md).

A vision-capable reviewer (you) looks at the images this tool produces. Nothing
here classifies anything; it only fetches frames cheaply and labels them so
timecodes are READ off the image, never computed from a tile index.

  mk.py meta     <film>                       resolve IA item + derivative, cache
  mk.py thumbs   <film>                       download IA's own thumbnails (free, ~60 s apart)
  mk.py tsheet   <film> [--a S] [--b S] [--page N]   contact sheet(s) from thumbnails
  mk.py window   <film> A B [--fps F]         remote-seek frames A..B (seconds), labelled sheet(s)
  mk.py frames   <film> T [T ...] [--w 480]   full-res frames at exact seconds, one labelled sheet
  mk.py put      <film> FILE.json             merge one film record into data/markers.json
  mk.py validate                              check data/markers.json invariants

Film = id from data/films.json. Everything is cached under .cache/markers/ (gitignored).
Politeness: <= ~2 requests/s to archive.org, generic User-Agent.
"""
import argparse, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache" / "markers"
MARKERS = ROOT / "data" / "markers.json"
UA = {"User-Agent": "ground-zero-marker-curation/1.0"}
KINDS = {"countdown", "detonation", "cloud", "shockwave", "effects"}
TAKES = {"first", "replay", "alt-angle"}
CONF = {"high", "medium", "low"}
STATUS = {"todo", "reviewed", "needs_human", "excluded"}


def films():
    return {f["id"]: f for f in json.loads((ROOT / "data/films.json").read_text())}


def hms(s):
    s = int(round(s))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def meta(film):
    d = CACHE / film
    d.mkdir(parents=True, exist_ok=True)
    p = d / "meta.json"
    if p.exists():
        return json.loads(p.read_text())
    ia = films()[film]["ia_identifier"]
    m = json.loads(get(f"https://archive.org/metadata/{ia}"))
    files = m.get("files", [])
    vids = [f for f in files if re.search(r"\.(mp4|m4v)$", f["name"], re.I)]
    vids.sort(key=lambda f: int(f.get("size") or 1 << 60))
    deriv = vids[0] if vids else None
    thumbs = sorted(
        (int(re.search(r"_(\d+)\.jpg$", f["name"]).group(1)), f["name"])
        for f in files if f.get("format") == "Thumbnail" and re.search(r"_(\d+)\.jpg$", f["name"])
    )
    runtime = None
    for f in files:
        if f.get("length"):
            try:
                runtime = float(f["length"]) if ":" not in str(f["length"]) else sum(float(x) * 60 ** i for i, x in enumerate(reversed(str(f["length"]).split(":"))))
                break
            except Exception:
                pass
    out = {"film": film, "ia": ia, "derivative": deriv["name"] if deriv else None,
           "url": f"https://archive.org/download/{ia}/{urllib.parse.quote(deriv['name'])}" if deriv else None,
           "runtime_s": runtime, "thumbs": thumbs, "title": m.get("metadata", {}).get("title")}
    p.write_text(json.dumps(out))
    return out


def load_font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def make_sheet(items, out, cols, tile_w, label_size=15):
    """items: [(seconds, image_path)] -> one labelled sheet."""
    imgs = []
    for t, p in items:
        im = Image.open(p).convert("RGB")
        h = round(im.height * tile_w / im.width)
        imgs.append((t, im.resize((tile_w, h), Image.LANCZOS)))
    th = max(i.height for _, i in imgs)
    rows = (len(imgs) + cols - 1) // cols
    pad = 3
    sheet = Image.new("RGB", (cols * (tile_w + pad) + pad, rows * (th + pad) + pad), (12, 12, 12))
    d = ImageDraw.Draw(sheet)
    font = load_font(label_size)
    for k, (t, im) in enumerate(imgs):
        r, c = divmod(k, cols)
        x, y = pad + c * (tile_w + pad), pad + r * (th + pad)
        sheet.paste(im, (x, y))
        lab = hms(t)
        w = d.textlength(lab, font=font)
        d.rectangle([x, y, x + w + 8, y + label_size + 6], fill=(255, 176, 0))
        d.text((x + 4, y + 2), lab, fill=(0, 0, 0), font=font)
    sheet.save(out, quality=88)
    return out


def cmd_meta(a):
    m = meta(a.film)
    print(json.dumps({k: m[k] for k in ("film", "ia", "derivative", "runtime_s", "title")}),
          f"| thumbs={len(m['thumbs'])} first={m['thumbs'][:1]} last={m['thumbs'][-1:]}")


def cmd_thumbs(a):
    m = meta(a.film)
    d = CACHE / a.film / "thumbs"
    d.mkdir(parents=True, exist_ok=True)

    def one(tn):
        t, name = tn
        p = d / f"{t:06d}.jpg"
        if not p.exists():
            p.write_bytes(get(f"https://archive.org/download/{m['ia']}/{urllib.parse.quote(name)}"))
            time.sleep(0.4)
        return p
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(one, m["thumbs"]))
    print(f"{a.film}: {len(m['thumbs'])} thumbnails cached")


def cmd_tsheet(a):
    m = meta(a.film)
    d = CACHE / a.film / "thumbs"
    if not d.exists():
        cmd_thumbs(a)
    items = [(t, d / f"{t:06d}.jpg") for t, _ in m["thumbs"] if a.a <= t <= a.b]
    per = a.cols * a.rows
    pages = [items[i:i + per] for i in range(0, len(items), per)]
    outs = []
    for n, pg in enumerate(pages):
        out = CACHE / a.film / f"tsheet_{a.a}_{a.b if a.b < 10**8 else 'end'}_p{n + 1}.jpg"
        make_sheet(pg, out, a.cols, a.tile)
        outs.append(out)
        print(f"{out}  [{hms(pg[0][0])} .. {hms(pg[-1][0])}] {len(pg)} tiles")
    if not outs:
        print("no thumbnails in range")


def cmd_window(a):
    """Frames from the remote derivative between A and B seconds at F fps.

    Tile labels come from each frame's REAL timestamp (ffmpeg showinfo), not
    from start + i/fps: the fps filter snaps to the nearest source frame, which
    drifts labels by up to ~1/(2*fps) seconds (a full second at 0.5 fps).
    """
    m = meta(a.film)
    start, end = float(a.A), float(a.B)
    fps = a.fps
    d = CACHE / a.film / f"win_{int(start)}_{int(end)}_{fps:g}fps"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("w_*.jpg"):
        f.unlink()
    gap = 1.0 / fps - 0.001
    vf = (f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{gap:.4f})',"
          f"showinfo,scale={a.tile * 2}:-1")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "info", "-ss", str(start), "-t", str(end - start),
           "-i", m["url"], "-vf", vf, "-fps_mode", "passthrough", "-q:v", "3", "-y", str(d / "w_%04d.jpg")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(r.stderr[-800:])
    times = [start + float(x) for x in re.findall(r"pts_time:([0-9.]+)", r.stderr)]
    frames = sorted(d.glob("w_*.jpg"))
    n = min(len(times), len(frames))
    items = list(zip(times[:n], frames[:n]))
    per = a.cols * a.rows
    for k in range(0, len(items), per):
        pg = items[k:k + per]
        out = d / f"sheet_p{k // per + 1}.jpg"
        make_sheet(pg, out, a.cols, a.tile)
        print(f"{out}  [{hms(pg[0][0])} .. {hms(pg[-1][0])}] {len(pg)} tiles @ {fps:g} fps")


def cmd_ranges(a):
    """One sheet per film: one row per time T, showing T-2 .. T+10 at 1 fps (13 tiles).

    Used to pin onsets that were only known to the interval between two coarse
    tiles. Labels are the frames' real timestamps (showinfo), never computed.
    """
    m = meta(a.film)
    d = CACHE / a.film / "ranges"
    d.mkdir(parents=True, exist_ok=True)
    cols = 13
    items = []
    for T in a.T:
        t0 = max(0.0, float(T) - 2)
        wd = d / f"r_{int(float(T))}"
        wd.mkdir(exist_ok=True)
        for f in wd.glob("*.jpg"):
            f.unlink()
        vf = "select='isnan(prev_selected_t)+gte(t-prev_selected_t,0.999)',showinfo,scale=%d:-1" % (a.tile * 2)
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "info", "-ss", str(t0), "-t", "13",
                            "-i", m["url"], "-vf", vf, "-fps_mode", "passthrough", "-q:v", "3", "-y",
                            str(wd / "w_%03d.jpg")], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit(r.stderr[-600:])
        times = [t0 + float(x) for x in re.findall(r"pts_time:([0-9.]+)", r.stderr)]
        frames = sorted(wd.glob("w_*.jpg"))
        row = list(zip(times, frames))[:cols]
        while len(row) < cols:  # pad a short row (end of film) with a black tile
            blank = wd / "blank.jpg"
            Image.new("RGB", (a.tile * 2, a.tile * 3 // 2), (0, 0, 0)).save(blank)
            row.append((row[-1][0] + 1 if row else t0, blank))
        items += row
    out = d / ("ranges_" + "_".join(str(int(float(t))) for t in a.T[:8]) + ".jpg")
    make_sheet(items, out, cols, a.tile)
    print(out, f"{len(a.T)} rows x {cols} tiles; row i covers T_i-2 .. T_i+10")


def cmd_frames(a):
    m = meta(a.film)
    d = CACHE / a.film / "frames"
    d.mkdir(parents=True, exist_ok=True)
    items = []
    for t in a.T:
        t = float(t)
        if t < 0:
            t = 0
        p = d / f"f_{t:.1f}.jpg"
        if not p.exists():
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(t), "-i", m["url"],
                            "-frames:v", "1", "-vf", f"scale={a.w * 2}:-1", "-q:v", "2", "-y", str(p)], check=True)
        items.append((t, p))
    out = d / ("sheet_" + "_".join(f"{int(float(t))}" for t in a.T[:6]) + ".jpg")
    make_sheet(items, out, min(a.cols, len(items)), a.w)
    print(out, " ".join(hms(t) for t, _ in items))


def read_markers():
    if MARKERS.exists():
        return json.loads(MARKERS.read_text())
    return {"schema": 1, "generated_by": "vision-agent curation, see docs/briefs/marker-curation-brief.md", "films": {}}


def cmd_put(a):
    rec = json.loads(Path(a.file).read_text())
    db = read_markers()
    f = films()[a.film]
    rec["ia_identifier"] = f["ia_identifier"]
    rec.setdefault("runtime_s", round(meta(a.film)["runtime_s"] or 0) or None)
    rec["markers"] = sorted(rec.get("markers", []), key=lambda m: m["t"])
    db["films"][a.film] = rec
    db["films"] = dict(sorted(db["films"].items(), key=lambda kv: list(films()).index(kv[0])))
    MARKERS.write_text(json.dumps(db, indent=2, ensure_ascii=False) + "\n")
    print(f"put {a.film}: status={rec['status']} markers={len(rec['markers'])}")


def cmd_validate(a):
    errs = []
    fl = films()
    db = read_markers()
    for fid, r in db["films"].items():
        if fid not in fl:
            errs.append(f"{fid}: unknown film id"); continue
        if r.get("ia_identifier") != fl[fid]["ia_identifier"]:
            errs.append(f"{fid}: ia_identifier mismatch")
        if r.get("status") not in STATUS:
            errs.append(f"{fid}: bad status {r.get('status')}")
        ms = r.get("markers", [])
        if [m["t"] for m in ms] != sorted(m["t"] for m in ms):
            errs.append(f"{fid}: markers not sorted")
        seen = set()
        low = False
        for m in ms:
            t = m.get("t")
            if not isinstance(t, int) or t < 0 or (r.get("runtime_s") and t > r["runtime_s"]):
                errs.append(f"{fid}: bad t {t}")
            if m.get("kind") not in KINDS: errs.append(f"{fid}@{t}: bad kind {m.get('kind')}")
            if m.get("take") not in TAKES: errs.append(f"{fid}@{t}: bad take {m.get('take')}")
            if m.get("confidence") not in CONF: errs.append(f"{fid}@{t}: bad confidence")
            lab = m.get("label") or ""
            if not lab or len(lab) > 80: errs.append(f"{fid}@{t}: label empty or >80 chars")
            if (t, m.get("kind")) in seen: errs.append(f"{fid}: duplicate ({t},{m.get('kind')})")
            seen.add((t, m.get("kind")))
            low = low or m.get("confidence") == "low"
        if r.get("status") == "reviewed":
            if not r.get("passes"): errs.append(f"{fid}: reviewed without passes")
            if not ms and not r.get("notes"): errs.append(f"{fid}: reviewed, no markers, no notes")
            if low: errs.append(f"{fid}: low-confidence marker requires status needs_human")
    missing = [i for i in fl if i not in db["films"]]
    for e in errs:
        print("ERROR", e)
    print(f"{len(db['films'])}/{len(fl)} films recorded; missing: {len(missing)}; errors: {len(errs)}")
    sys.exit(1 if errs else 0)


def main():
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    for n in ("meta", "thumbs"):
        q = s.add_parser(n); q.add_argument("film"); q.set_defaults(fn=globals()["cmd_" + n])
    q = s.add_parser("tsheet"); q.add_argument("film"); q.add_argument("--a", type=int, default=0)
    q.add_argument("--b", type=int, default=10**9); q.add_argument("--cols", type=int, default=6)
    q.add_argument("--rows", type=int, default=4); q.add_argument("--tile", type=int, default=250)
    q.set_defaults(fn=cmd_tsheet)
    q = s.add_parser("window"); q.add_argument("film"); q.add_argument("A"); q.add_argument("B")
    q.add_argument("--fps", type=float, default=1); q.add_argument("--cols", type=int, default=5)
    q.add_argument("--rows", type=int, default=4); q.add_argument("--tile", type=int, default=320)
    q.set_defaults(fn=cmd_window)
    q = s.add_parser("frames"); q.add_argument("film"); q.add_argument("T", nargs="+")
    q.add_argument("--w", type=int, default=400); q.add_argument("--cols", type=int, default=5)
    q.set_defaults(fn=cmd_frames)
    q = s.add_parser("ranges"); q.add_argument("film"); q.add_argument("T", nargs="+")
    q.add_argument("--tile", type=int, default=120); q.set_defaults(fn=cmd_ranges)
    q = s.add_parser("put"); q.add_argument("film"); q.add_argument("file"); q.set_defaults(fn=cmd_put)
    q = s.add_parser("validate"); q.set_defaults(fn=cmd_validate)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
