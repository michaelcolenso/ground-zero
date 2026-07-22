#!/usr/bin/env python3
"""Phase 2 — review pack generator.

Emits review/index.html: one row per analyzed film — annotated contact sheet,
event table with scores, and ?start= embed links. The contact sheet is the
highest-leverage review artifact: a person verifies a film at a glance.

Also emits review/queue.json — the films/events that need human eyes under the
sampling protocol (docs/review-protocol.md):
  (a) zero-detection films where a detonation is expected (all LLNL shot films)
  (b) medium-confidence events (0.85 ≤ score < 0.95)
  (c) a 10% deterministic random sample of high-confidence events (≥ 0.95),
      stratified by tier

Usage:
  .venv/bin/python scripts/build_review_pack.py [--seed 42]
"""
import json, random, sys, html
from pathlib import Path

ROOT = Path(__file__).parent.parent
CACHE = ROOT / ".cache/detonations"
OUT = ROOT / "review"
MEDIUM_LO, MEDIUM_HI = 0.85, 0.95


def collect():
    films = []
    shot_map = {}
    sm = ROOT / "data/corpus/shot_map.json"
    if sm.exists():
        shot_map = json.loads(sm.read_text())
    harvested = {}
    fh = ROOT / "data/corpus/films_harvested.jsonl"
    if fh.exists():
        for line in fh.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                harvested[r["ia_identifier"]] = r
    for d in sorted(CACHE.iterdir()):
        if d.name.startswith("_") or not d.is_dir():
            continue
        dj = d / "detonations_clip.json"
        if not dj.exists():
            continue
        det = json.loads(dj.read_text())
        ia = det["ia_identifier"]
        sheet = d / "annotated_contact.png"
        meta = harvested.get(ia, {})
        films.append({
            "key": det["film_id"], "ia": ia,
            "title": meta.get("title") or det["film_id"],
            "tier": meta.get("tier", "T0"),
            "is_llnl_shot": ia in shot_map,
            "events": det.get("detonations", []),
            "sheet": str(sheet.relative_to(ROOT)) if sheet.exists() else None,
            "scan_every_s": det.get("scan_every_s"),
            "provenance": det.get("provenance", {}),
        })
    return films


def build_queue(films, seed):
    rng = random.Random(seed)
    queue = {"zero_expected": [], "medium": [], "high_sample": []}
    for f in films:
        if not f["events"] and f["is_llnl_shot"]:
            queue["zero_expected"].append(f["key"])
        for e in f["events"]:
            if MEDIUM_LO <= e["score"] < MEDIUM_HI:
                queue["medium"].append({"film": f["key"], "t": e["t"], "score": e["score"]})
    by_tier = {}
    for f in films:
        for e in f["events"]:
            if e["score"] >= MEDIUM_HI:
                by_tier.setdefault(f["tier"], []).append({"film": f["key"], "t": e["t"], "score": e["score"]})
    for tier, evs in sorted(by_tier.items()):
        rng.shuffle(evs)
        queue["high_sample"] += evs[: max(1, round(len(evs) * 0.10))]
    return queue


def render(films, queue):
    rows = []
    for f in films:
        ev_rows = "".join(
            f"<tr><td>{html.escape(e['timecode'])}</td><td>{e['score']:.3f}</td>"
            f"<td class='{e['confidence']}'>{e['confidence']}</td>"
            f"<td><a href='{e['embed_at']}' target='_blank'>▶ verify</a></td></tr>"
            for e in f["events"]) or "<tr><td colspan=4 class='none'>no detections</td></tr>"
        sheet = (f"<a href='../{f['sheet']}' target='_blank'><img loading='lazy' src='../{f['sheet']}'></a>"
                 if f["sheet"] else "<span class='none'>no sheet</span>")
        flag = ""
        if f["key"] in queue["zero_expected"]:
            flag = "<b class='flag'>REVIEW: zero detections, shot expected</b>"
        rows.append(f"""<section>
<h2>{html.escape(f['title'])} <small>{f['key']} · {f['tier']} · scan every {f['scan_every_s']}s</small></h2>
{flag}
<div class=sheet>{sheet}</div>
<table><thead><tr><th>time</th><th>score</th><th>confidence</th><th>embed</th></tr></thead>{ev_rows}</table>
</section>""")
    return f"""<!doctype html><meta charset=utf-8>
<title>Ground Zero — detonation review pack</title>
<style>
 body{{font:14px/1.45 system-ui;margin:2rem auto;max-width:1100px;padding:0 1rem;background:#111;color:#eee}}
 h1{{font-size:1.4rem}} h2{{font-size:1.05rem;margin-top:2.5rem}} small{{color:#999;font-weight:400}}
 section{{border-top:1px solid #333;padding-top:1rem}}
 img{{max-width:100%;background:#000}}
 table{{border-collapse:collapse;margin:.5rem 0}} td,th{{border:1px solid #333;padding:.2rem .6rem}}
 .high{{color:#7d7}} .medium{{color:#fd5}} .none{{color:#777}} .flag{{color:#f66}}
 a{{color:#8cf}} #queue li{{margin:.2rem 0}}
</style>
<h1>Detonation review pack — {len(films)} film(s)</h1>
<div id=queue>
<b>Review queue</b>
<ul>
<li>(a) zero-detection shot films: {len(queue['zero_expected'])}</li>
<li>(b) medium-confidence events: {len(queue['medium'])}</li>
<li>(c) high-confidence 10% sample: {len(queue['high_sample'])}</li>
</ul>
Log decisions to <code>data/corpus/review_log.csv</code> per docs/review-protocol.md.
</div>
{''.join(rows)}"""


def main():
    seed = 42
    if "--seed" in sys.argv:
        seed = int(sys.argv[sys.argv.index("--seed") + 1])
    films = collect()
    queue = build_queue(films, seed)
    OUT.mkdir(exist_ok=True)
    (OUT / "queue.json").write_text(json.dumps(queue, indent=2))
    (OUT / "index.html").write_text(render(films, queue))
    print(f"✓ review pack: {len(films)} films · queue (a){len(queue['zero_expected'])} "
          f"(b){len(queue['medium'])} (c){len(queue['high_sample'])} → review/index.html")


if __name__ == "__main__":
    main()
