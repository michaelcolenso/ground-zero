#!/usr/bin/env python3
"""Phase 1 — batch detonation detection runner.

One command runs N films unattended, kill-safe:

  .venv/bin/python scripts/detect_batch.py --manifest data/corpus/films_harvested.jsonl \
      --tier T2 --workers 2 --limit 10

Input manifest: data/corpus/films_harvested.jsonl (default) or
--films-json data/films.json. Rows with license_bucket "review-exclude" are
skipped automatically (nothing in bucket (d) advances past Phase 1).

Per-film state machine persisted in .cache/detonations/<key>/state.json:
  pending → downloaded → analyzed (scan+detect+refine+sheet) → done
Every stage is skip-if-done and writes via tmp-file + atomic rename, so
kill -9 mid-run is safe and reruns are no-ops.

Flags:
  --workers N        analysis process pool, one CLIP model per worker
                     (~600 MB RAM each; default 2)
  --limit N          only the first N eligible films
  --tier T           only rows whose tier matches (T0/T1/T2/T3)
  --only-status S    only films whose state is S (e.g. failed, pending)
  --keep-video       keep the downloaded derivative (default: delete after
                     analysis to hold the disk budget)
  --download-concurrency N   max simultaneous downloads (default 2, IA pacing)

Aggregates .cache/detonations/_batch/summary.json (per-stage timings, event
counts, failures) and _batch/failures.jsonl (identifier, stage, stderr tail).
"""
import argparse, json, os, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent.parent
CACHE = ROOT / ".cache/detonations"
BATCH = CACHE / "_batch"
STAGES = ["downloaded", "analyzed", "done"]

sys.path.insert(0, str(ROOT))


def atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def read_state(key: str) -> dict:
    p = CACHE / key / "state.json"
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            return {"stage": "pending"}
    return {"stage": "pending"}


def write_state(key: str, patch: dict):
    st = read_state(key)
    st.update(patch)
    atomic_write(CACHE / key / "state.json", json.dumps(st, indent=2))


def load_manifest(args) -> list[dict]:
    rows = []
    if args.films_json:
        films = json.loads((ROOT / args.films_json).read_text())
        for f in films:
            rows.append({"key": f["id"], "ia_identifier": f["ia_identifier"],
                         "tier": "T0", "license_bucket": "us-gov-pd"})
    else:
        for line in (ROOT / args.manifest).read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            rows.append({"key": r["id"], "ia_identifier": r["ia_identifier"],
                         "tier": r.get("tier"), "license_bucket": r.get("license_bucket")})
    # Nothing in bucket (d) advances past Phase 1.
    rows = [r for r in rows if r["license_bucket"] != "review-exclude"]
    if args.tier:
        rows = [r for r in rows if r["tier"] == args.tier]
    if args.only_status:
        rows = [r for r in rows if read_state(r["key"]).get("stage", "pending") == args.only_status
                or (args.only_status == "pending" and read_state(r["key"]).get("stage") is None)]
    if args.limit:
        rows = rows[: args.limit]
    return rows


def download_one(row: dict) -> tuple[str, bool, str]:
    """Download stage. Returns (key, ok, err)."""
    key = row["key"]
    st = read_state(key)
    if st.get("stage") == "done":
        return key, True, ""  # video may already be deleted; nothing to do
    has_video = any((CACHE / key).glob(f"*.{e}") for e in ("mp4", "m4v", "ogv", "webm"))
    if st.get("stage") in ("downloaded", "analyzed") and st.get("derivative") and has_video:
        return key, True, ""
    t0 = time.time()
    p = subprocess.run(
        ["node", str(ROOT / "scripts/ia_download.mjs"), key, row["ia_identifier"]],
        capture_output=True, text=True, cwd=ROOT)
    if p.returncode != 0:
        err = (p.stderr or p.stdout).strip()[-500:]
        write_state(key, {"stage": "failed", "failed_stage": "downloaded", "error": err})
        return key, False, err
    st = read_state(key)
    st["download_s"] = round(time.time() - t0, 2)
    write_state(key, st)
    return key, True, ""


def analyze_one(row: dict, keep_video: bool) -> dict:
    """Scan→detect→refine→sheet stage (runs in a worker process)."""
    key, ia = row["key"], row["ia_identifier"]
    t0 = time.time()
    result_json = CACHE / key / "detonations_clip.json"
    if read_state(key).get("stage") in ("analyzed", "done") and result_json.exists():
        return {"key": key, "ok": True, "skipped": True}
    st = read_state(key)
    p = subprocess.run(
        [sys.executable, str(ROOT / "scripts/detect_detonations.py"), "--ia-id", ia, "--key", key],
        capture_output=True, text=True, cwd=ROOT, env=os.environ.copy())
    if p.returncode != 0 or not result_json.exists():
        err = (p.stderr or p.stdout).strip()[-500:]
        write_state(key, {"stage": "failed", "failed_stage": "analyzed", "error": err})
        return {"key": key, "ok": False, "stage": "analyzed", "error": err}
    det = json.loads(result_json.read_text())
    dur_json = CACHE / key / "stage_durations.json"
    stages = json.loads(dur_json.read_text()) if dur_json.exists() else {}
    write_state(key, {"stage": "done", "ia_identifier": ia,
                      "derivative": st.get("derivative"),
                      "events": len(det.get("detonations", [])),
                      "stage_durations": {**stages, "total_s": round(time.time() - t0, 2)},
                      "analyzed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    if not keep_video:
        for ext in ("mp4", "m4v", "ogv", "webm"):
            for v in (CACHE / key).glob(f"*.{ext}"):
                v.unlink()
    return {"key": key, "ok": True, "events": len(det.get("detonations", [])),
            "durations": {**stages, "total_s": round(time.time() - t0, 2)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="data/corpus/films_harvested.jsonl")
    ap.add_argument("--films-json", default=None)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--tier", default=None)
    ap.add_argument("--only-status", default=None)
    ap.add_argument("--keep-video", action="store_true")
    ap.add_argument("--download-concurrency", type=int, default=2)
    args = ap.parse_args()

    rows = load_manifest(args)
    print(f"◆ {len(rows)} film(s) eligible · workers={args.workers} · "
          f"download-concurrency={args.download_concurrency}")

    failures, results = [], []
    started = time.time()

    # Stage 1: downloads (bounded concurrency, IA pacing).
    with ThreadPoolExecutor(max_workers=args.download_concurrency) as pool:
        for key, ok, err in pool.map(download_one, rows):
            if not ok:
                failures.append({"identifier": key, "stage": "downloaded", "stderr_tail": err})

    # Stage 2: analysis (process pool; one CLIP model per worker).
    todo = [r for r in rows if r["key"] not in {f["identifier"] for f in failures}
            and read_state(r["key"]).get("stage") != "done"]
    skip_done = [r["key"] for r in rows if read_state(r["key"]).get("stage") == "done"]
    if skip_done:
        print(f"  · {len(skip_done)} already done (skipped)")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(analyze_one, r, args.keep_video) for r in todo]
        for f in futs:
            res = f.result()
            results.append(res)
            if not res.get("ok"):
                failures.append({"identifier": res["key"], "stage": res.get("stage"),
                                 "stderr_tail": res.get("error", "")})
            else:
                print(f"  ✓ {res['key']} ({res.get('events', '·')} events)"
                      + (" [cached]" if res.get("skipped") else ""))

    atomic_write(BATCH / "failures.jsonl",
                 "".join(json.dumps(f) + "\n" for f in failures))
    states = {r["key"]: read_state(r["key"]) for r in rows}
    summary = {
        "ran_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "wall_clock_s": round(time.time() - started, 2),
        "films_eligible": len(rows),
        "films_done": sum(1 for s in states.values() if s.get("stage") == "done"),
        "films_failed": len(failures),
        "events_total": sum(s.get("events", 0) for s in states.values() if s.get("stage") == "done"),
        "per_film": {k: {"stage": s.get("stage"), "events": s.get("events"),
                         "durations": s.get("stage_durations"),
                         "download_s": s.get("download_s")} for k, s in states.items()},
    }
    atomic_write(BATCH / "summary.json", json.dumps(summary, indent=2))
    print(f"\n◆ done {summary['films_done']}/{len(rows)} · {summary['events_total']} events · "
          f"{len(failures)} failed · wall {summary['wall_clock_s']}s")
    print(f"  summary → {BATCH.relative_to(ROOT)}/summary.json")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
