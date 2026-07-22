#!/usr/bin/env python3
"""Phase 1 — ground-truth quality gate.

Compares each labeled film's .cache/detonations/<id>/detonations_clip.json
against data/corpus/groundtruth.json and reports precision/recall.

Gate rules (per film):
  - every anchor/event in ground truth must have a detected event within
    tolerance_s (default ±30 s) — these are RECALL misses otherwise;
  - if expected_count is given, detected count must match exactly
    (extra detections are candidate false positives);
  - if expected_min_count / windows are given, at least one detected event
    must land in each window.

Exit 0 when every labeled film passes; exit 1 on any regression.
Films marked pending_labeling are skipped (with a reminder) until the
Phase 1 pilot hand-labels them.

Usage: .venv/bin/python scripts/validate_groundtruth.py [--verbose]
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
GT = ROOT / "data/corpus/groundtruth.json"
CACHE = ROOT / ".cache/detonations"


def match(detected_ts, target, tol):
    return min((abs(t - target) for t in detected_ts), default=None) is not None and \
           min(abs(t - target) for t in detected_ts) <= tol


def check_film(f, tol, verbose):
    out = CACHE / f["film_id"] / "detonations_clip.json"
    if not out.exists():
        return False, [f"no detonations_clip.json — run the pipeline for {f['film_id']} first"]
    det = json.loads(out.read_text())
    events = det.get("detonations", [])
    ts = [e["t"] for e in events]
    problems = []

    anchors = f.get("events") or f.get("anchors") or []
    matched_anchors = 0
    for a in anchors:
        if match(ts, a["t"], tol):
            matched_anchors += 1
        else:
            problems.append(f"MISS: expected detonation near {a['t']}s ({a.get('label','')}) not detected within ±{tol}s")

    if "expected_count" in f:
        if len(events) != f["expected_count"]:
            problems.append(f"COUNT: detected {len(events)} event(s), expected {f['expected_count']}")

    if "expected_min_count" in f and len(events) < f["expected_min_count"]:
        problems.append(f"COUNT: detected {len(events)} event(s), expected at least {f['expected_min_count']}")

    for w in f.get("windows", []):
        if not any(w["start"] - tol <= t <= w["end"] + tol for t in ts):
            problems.append(f"WINDOW: no detected event in {w['start']}–{w['end']}s ({w.get('label','')})")

    n_events = len(anchors)
    recall = matched_anchors / n_events if n_events else None
    precision = matched_anchors / len(events) if events and n_events else None
    if verbose:
        print(f"    detected: {sorted(ts)}")
    if recall is not None:
        print(f"    recall {recall:.2f} ({matched_anchors}/{n_events})"
              + (f" · precision≈{precision:.2f}" if precision is not None else ""))
    return not problems, problems


def main():
    verbose = "--verbose" in sys.argv
    gt = json.loads(GT.read_text())
    tol = gt.get("tolerance_s", 30)
    labeled = [f for f in gt["films"] if not f.get("pending_labeling")]
    pending = [f for f in gt["films"] if f.get("pending_labeling")]

    print(f"◆ ground-truth gate · {len(labeled)} labeled film(s), tolerance ±{tol}s")
    failed = 0
    for f in labeled:
        print(f"  ● {f['film_id']} ({f['mode']})")
        ok, problems = check_film(f, tol, verbose)
        if ok:
            print("    ✓ pass")
        else:
            failed += 1
            for p in problems:
                print(f"    ✘ {p}")
    if pending:
        print(f"  · {len(pending)} film(s) pending hand-labeling (skipped): "
              + ", ".join(f["film_id"] for f in pending))

    if failed:
        print(f"\n✘ GATE FAILED — {failed}/{len(labeled)} film(s) regressed. "
              "Do not merge prompt/threshold changes; fix the pipeline instead.")
        sys.exit(1)
    print("\n✓ GATE GREEN — no regression vs. ground truth")


if __name__ == "__main__":
    main()
