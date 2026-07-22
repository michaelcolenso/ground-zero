#!/usr/bin/env python3
"""Phase 3 — dataset builder.

Merges per-film .cache/detonations/*/detonations_clip.json +
data/corpus/review_overrides.json + data/corpus/shot_map.json into the
canonical, versioned, citable dataset. Validates against dataset/schema.json
and exits non-zero on violation. Detector output is never hand-edited —
corrections flow through review_overrides.json only.

Outputs:
  data/detonations.json        repo-canonical (site build consumes this)
  dataset/detonations.json     standalone release artifact (top block + films + shots)
  dataset/detonations.csv      one row per event (Excel/pandas friendly)

Usage:
  .venv/bin/python scripts/build_dataset.py [--version 1.0.0] [--validate-only]
"""
import argparse, csv, io, json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).parent.parent
CACHE = ROOT / ".cache/detonations"
DATASET = ROOT / "dataset"
OVERRIDES = ROOT / "data/corpus/review_overrides.json"
SHOT_MAP = ROOT / "data/corpus/shot_map.json"
REVIEW_LOG = ROOT / "data/corpus/review_log.csv"
SCHEMA = DATASET / "schema.json"
DEFAULT_VERSION = "1.0.0"


def git_sha():
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def load_json(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def collect_films():
    """All analyzed films (state done) keyed by ia_identifier."""
    films = {}
    for dj in sorted(CACHE.glob("*/detonations_clip.json")):
        key = dj.parent.name
        state = load_json(dj.parent / "state.json", {})
        if state.get("stage") != "done":
            print(f"  · skipping {key} (state={state.get('stage','?')}, not done)")
            continue
        det = json.loads(dj.read_text())
        films[det["ia_identifier"]] = det
    return films


def load_review_log():
    """review_log.csv → {(film, t±2): decision}. Rejects missing from
    overrides are reported (they should have override entries)."""
    decisions = {}
    if not REVIEW_LOG.exists():
        return decisions
    rows = list(csv.DictReader(io.StringIO(REVIEW_LOG.read_text())))
    for r in rows:
        try:
            decisions.setdefault(r["film"], []).append((int(float(r["event_t"])), r["decision"], r.get("reason_code", "")))
        except (KeyError, ValueError):
            print(f"  ! malformed review_log row ignored: {r}")
    return decisions


def apply_overrides(films, overrides, review_decisions):
    """Returns (films_with_status, warnings). Events get review_status:
    'confirmed' if a reviewer confirmed, 'auto' otherwise, 'override-added'
    for reviewer-added events."""
    warnings = []
    removed = added = 0
    rm = [r for r in overrides.get("remove", []) if "film" in r]
    add = [a for a in overrides.get("add", []) if "film" in a]

    def matches(ev, film_keys, t, tol=2):
        return ev.get("_film") in film_keys and abs(ev["t"] - t) <= tol

    # index events for matching
    all_events = []
    for ia, det in films.items():
        for ev in det.get("detonations", []):
            ev["_film"] = det["film_id"]
            ev["_ia"] = ia
            all_events.append(ev)

    for r in rm:
        keys = {r["film"]}
        hits = [ev for ev in all_events if matches(ev, keys, r["t"])]
        # also allow matching by ia_identifier
        hits += [ev for ev in all_events if ev["_ia"] == r["film"] and abs(ev["t"] - r["t"]) <= 2 and ev not in hits]
        if not hits:
            warnings.append(f"override remove matched nothing: {r}")
            continue
        for h in hits:
            h["_removed"] = True
            removed += 1

    # review_status from the log
    for ia, det in films.items():
        kept = []
        for ev in det.get("detonations", []):
            if ev.pop("_removed", False):
                continue
            decs = review_decisions.get(det["film_id"], []) + review_decisions.get(ia, [])
            status = "auto"
            for t, decision, _rc in decs:
                if abs(ev["t"] - t) <= 2:
                    if decision == "confirm":
                        status = "confirmed"
                    elif decision == "reject":
                        warnings.append(f"review_log rejects {det['film_id']}@{t} but no matching override remove entry")
            ev["review_status"] = status
            ev.pop("_film", None); ev.pop("_ia", None)
            kept.append(ev)
        det["detonations"] = kept

    for a in add:
        target = a["film"]
        det = films.get(target) or next((d for d in films.values() if d["film_id"] == target), None)
        if not det:
            warnings.append(f"override add targets unknown film: {a}")
            continue
        t = int(a["t"])
        det["detonations"].append({
            "t": t,
            "timecode": f"{t//3600:02d}:{(t%3600)//60:02d}:{t%60:02d}",
            "score": None,
            "confidence": "review",
            "window": None,
            "embed_at": f"https://archive.org/embed/{det['ia_identifier']}?start={max(0, t-2)}",
            "review_status": "override-added",
        })
        added += 1
    for det in films.values():
        det["detonations"].sort(key=lambda e: e["t"])
    return warnings, removed, added


def build_shots(films, shot_map):
    """Shot-level rollup: same shot across N camera rolls → 1 shot entry.
    Per-film event times are relative to each roll, so the shot entry links
    per-film events rather than inventing a canonical clock."""
    groups = {}
    for ia, shot in shot_map.items():
        key = shot["dedupe_key"]
        g = groups.setdefault(key, {
            "shot_key": key,
            "operation": shot["operation"],
            "shot": shot["shot"],
            "roll_example": shot["roll"],
            "test_date": None,  # enriched from DOE/NV-209 where known (shot_map)
            "films": [],
        })
        det = films.get(ia)
        g["films"].append({
            "ia_identifier": ia,
            "roll": shot["roll"],
            "variant": shot.get("variant"),
            "events": (det or {}).get("detonations", []),
        })
    return sorted(groups.values(), key=lambda g: g["shot_key"])


def aggregate_pipeline(films):
    provs = [d.get("provenance", {}) for d in films.values()]
    threshold_sets = {json.dumps(p["thresholds"], sort_keys=True)
                      for p in provs if p.get("thresholds")}
    thresholds = json.loads(threshold_sets.pop()) if len(threshold_sets) == 1 else \
        sorted(json.loads(t) for t in threshold_sets) or None
    return {
        "git_sha": git_sha(),
        "model": next(iter({p.get("model") for p in provs if p.get("model")}), None),
        "prompts_sha256": sorted({p.get("prompts_sha256") for p in provs if p.get("prompts_sha256")}),
        "thresholds": thresholds,
    }


def build(version):
    films = collect_films()
    overrides = load_json(OVERRIDES, {"remove": [], "add": []})
    shot_map = load_json(SHOT_MAP, {})
    decisions = load_review_log()
    warnings, removed, added = apply_overrides(films, overrides, decisions)
    shots = build_shots(films, shot_map)

    film_entries = []
    for ia, det in sorted(films.items()):
        film_entries.append({
            "film_id": det["film_id"],
            "ia_identifier": ia,
            "scan_every_s": det.get("scan_every_s"),
            "events": det.get("detonations", []),
            "provenance": det.get("provenance"),
        })

    doc = {
        "dataset_version": version,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "license": "CC0-1.0",
        "pipeline": aggregate_pipeline(films),
        "citation": "Colenso, M. Ground Zero Detonations: detonation timestamps in declassified U.S. nuclear test films (Internet Archive corpus). "
                    f"Version {version}. https://github.com/michaelcolenso/ground-zero",
        "films": film_entries,
        "shots": shots,
        "stats": {
            "films": len(film_entries),
            "events": sum(len(f["events"]) for f in film_entries),
            "shots": len(shots),
            "events_reviewed": sum(1 for f in film_entries for e in f["events"] if e["review_status"] != "auto"),
            "overrides_applied": {"removed": removed, "added": added},
        },
    }
    return doc, warnings


def to_csv(doc):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["dataset_version", "ia_identifier", "film_id", "t", "timecode", "score",
                "confidence", "window_start", "window_end", "embed_at", "review_status", "shot_key"])
    shot_by_ia = {}
    for s in doc["shots"]:
        for f in s["films"]:
            shot_by_ia[f["ia_identifier"]] = s["shot_key"]
    for f in doc["films"]:
        for e in f["events"]:
            w.writerow([doc["dataset_version"], f["ia_identifier"], f["film_id"], e["t"], e["timecode"],
                        e["score"] if e["score"] is not None else "", e["confidence"],
                        (e["window"] or ["", ""])[0], (e["window"] or ["", ""])[1],
                        e["embed_at"], e["review_status"], shot_by_ia.get(f["ia_identifier"], "")])
    return buf.getvalue()


def validate(doc):
    import jsonschema
    schema = json.loads(SCHEMA.read_text())
    jsonschema.validate(doc, schema)
    # cross-checks
    n_csv = sum(len(f["events"]) for f in doc["films"])
    assert doc["stats"]["events"] == n_csv, "stats.events mismatch"
    for f in doc["films"]:
        for e in f["events"]:
            assert e.get("review_status"), f"event missing review_status: {f['ia_identifier']}@{e.get('t')}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=DEFAULT_VERSION)
    ap.add_argument("--validate-only", action="store_true")
    args = ap.parse_args()

    if args.validate_only:
        doc = json.loads((DATASET / "detonations.json").read_text())
        validate(doc)
        print(f"✓ dataset/detonations.json valid (v{doc['dataset_version']}, "
              f"{doc['stats']['films']} films, {doc['stats']['events']} events)")
        return

    doc, warnings = build(args.version)
    for w in warnings:
        print(f"  ! {w}")
    DATASET.mkdir(exist_ok=True)
    validate(doc)

    (ROOT / "data/detonations.json").write_text(json.dumps(doc, indent=2) + "\n")
    (DATASET / "detonations.json").write_text(json.dumps(doc, indent=2) + "\n")
    (DATASET / "detonations.csv").write_text(to_csv(doc))
    print(f"✓ dataset v{args.version}: {doc['stats']['films']} films · "
          f"{doc['stats']['events']} events · {doc['stats']['shots']} shots")
    print(f"  data/detonations.json · dataset/detonations.json · dataset/detonations.csv")
    if warnings:
        sys.exit(2)  # built, but review the warnings


if __name__ == "__main__":
    main()
