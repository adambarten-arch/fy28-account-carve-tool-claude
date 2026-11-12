#!/usr/bin/env python3
"""Ranking Matrix test (Nov 11). Builds one engine run per soft-lock ranking x over-band release (5 x 2 = 10 runs) for ONE segment on the same DBX,
then scores each run so the best ranking can be chosen at intake. Resumable: a run whose engine_book_summary.csv exists is not rebuilt.
Usage: python3 ranking_matrix_test.py <segment> <dbx_csv> [--set key=value ...] [--only N]   (e.g. python3 ranking_matrix_test.py cor_us "$DBX")
Nov 11: no winner is flagged in the results; the dashboard shows a recommendation only on request. Writes test_runs/ranking_matrix_<segment>/results.json + results.csv. Priority for a recommendation (Adam, Nov 11): disruption, then BEAR in band, then geo alignment, then vertical alignment."""
import sys, os, json, subprocess, itertools, argparse
import pandas as pd, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
RANKINGS = ["smallest_over_band", "stratified", "target_seeking", "highest_first", "random"]
ap = argparse.ArgumentParser(); ap.add_argument("segment"); ap.add_argument("dbx"); ap.add_argument("--set", nargs="*", default=[]); ap.add_argument("--only", type=int, default=0, help="build at most N missing runs this call (for time-boxed calls)")
ap.add_argument("--plan", default=None, help="saved plan (plan_form.json): its engine settings are checked and passed to every build (plan_to_build.py); ranking and release are the two things the matrix varies")
ap.add_argument("--jobs", type=int, default=1, help="builds run at the same time (same results)")
a = ap.parse_args()
PLAN_SETS, PLAN_USED = [], None
if a.plan:   # Nov 12: the matrix uses the same translator as a real run, so it runs on the saved plan's settings
    import plan_to_build as _ptb
    _pre = _ptb.pre(a.plan, None)
    if _pre["problems"]: raise SystemExit("saved plan does not pass the settings check:\n  " + "\n  ".join(_pre["problems"]))
    PLAN_SETS = [x for x in _pre["set_args"] if x.split("=")[0] not in ("ranking", "release_over_band")]; PLAN_USED = PLAN_SETS
a.set = list(a.set) + PLAN_SETS
OUT = os.path.join(HERE, "test_runs", f"ranking_matrix_{a.segment}"); os.makedirs(OUT, exist_ok=True)
built = 0
todo = []
import hashlib, time
def _sha(path): return hashlib.sha256(open(path, "rb").read()).hexdigest()
def _stamp(rk, rel): return dict(dbx_sha256=_sha(a.dbx), engine_sha256=_sha(os.path.join(HERE, "build_carve.py")), segment_sha256=_sha(os.path.join(HERE, "segments", a.segment + ".json")), set_args=sorted(a.set), ranking=rk, release=rel)
for rk, rel in itertools.product(RANKINGS, (False, True)):
    d = os.path.join(OUT, f"{rk}_{'rel' if rel else 'norel'}")
    if os.path.exists(os.path.join(d, "engine_book_summary.csv")):
        # Nov 12: a finished build is reused only if it was built with the same DBX, engine, segment file and settings; otherwise it is moved aside and rebuilt (the Nov 12 COR US matrix reused run2-era builds)
        try: same = json.load(open(os.path.join(d, "matrix_inputs.json"))) == _stamp(rk, rel)
        except Exception: same = False
        if same: continue
        os.rename(d, d + "_stale_" + time.strftime("%Y%m%d_%H%M%S")); print("stale build moved aside, rebuilding:", rk, rel, flush=True)
    if a.only and len(todo) >= a.only: continue
    os.makedirs(d, exist_ok=True); todo.append((rk, rel, d))
def _build(t):
    rk, rel, d = t
    cmd = [sys.executable, os.path.join(HERE, "build_carve.py"), a.dbx, d, "--segment", os.path.join(HERE, "segments", a.segment + ".json"), "--method", "engine", "--iteration", "ranking_matrix",
           "--set", f"ranking={rk}", f"release_over_band={'true' if rel else 'false'}"] + a.set
    r = subprocess.run(cmd, capture_output=True, text=True); open(d + ".log", "w").write(r.stdout + r.stderr)
    return t, r
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
    for (rk, rel, d), r in ex.map(_build, todo):
        if r.returncode: print("FAILED", rk, rel, r.stderr[-300:]); continue
        json.dump(_stamp(rk, rel), open(os.path.join(d, "matrix_inputs.json"), "w"), indent=1); built += 1; print("built", rk, rel, flush=True)
rows = []
for rk, rel in itertools.product(RANKINGS, (False, True)):
    d = os.path.join(OUT, f"{rk}_{'rel' if rel else 'norel'}")
    try: b = pd.read_csv(os.path.join(d, "engine_book_summary.csv")); p = pd.read_csv(os.path.join(d, "engine_placement.csv"))
    except Exception: continue
    cur = p[p.current_book.notna()]; kept = cur[cur.current_book == cur.proposed_book]
    g = lambda c: float(b[c].mean()) if c in b and b[c].notna().any() else None
    rows.append(dict(ranking=rk, release=rel, books=int(len(b)), bear_in_band=int(b.bear_in_band.sum()), bear_sd=float(b.proposed_bear.std(ddof=0)),
        mean_abs_dev_pct=float(b.bear_vs_target.abs().mean() * 100), cust_in_band=int(b.customer_families_in_band.sum()), acc_in_band=int(b.accounts_in_band.sum()),
        retained_ok=int(b.retained_ok.sum()), within_cap=int(b.within_disruption_cap.sum()), disruption_avg_pct=float(b.disruption_pct.mean() * 100), disruption_max_pct=float(b.disruption_pct.max() * 100), bear_kept_pct=float(kept.hierarchy_bear.sum() / cur.hierarchy_bear.sum() * 100), bear_moved=float(cur.hierarchy_bear.sum() - kept.hierarchy_bear.sum()), bear_moved_pct=float((1 - kept.hierarchy_bear.sum() / cur.hierarchy_bear.sum()) * 100), fam_moved=int(len(cur) - len(kept)),
        geo_aligned_avg_pct=(g("geo_aligned_pct") * 100 if g("geo_aligned_pct") is not None else None), vert_aligned_avg_pct=(g("vertical_aligned_pct") * 100 if g("vertical_aligned_pct") is not None else None),
        geo_fam_avg_pct=(g("geo_aligned_fam_pct") * 100 if g("geo_aligned_fam_pct") is not None else None), vert_fam_avg_pct=(g("vertical_aligned_fam_pct") * 100 if g("vertical_aligned_fam_pct") is not None else None)))   # Nov 12: aggregated-family pair beside the total-accounts pair
if rows:
    # Nov 11: no 'best' flag is stored; the page orders by Adam's priority only when he asks: disruption first, then books in band, then geo alignment, then vertical alignment.
    json.dump(dict(segment=a.segment, dbx=os.path.basename(a.dbx), settings_used=(PLAN_USED if a.plan else "segment file defaults (plan not given)"), plan_file=(os.path.basename(a.plan) if a.plan else None), built_at=pd.Timestamp.utcnow().isoformat(), complete=len(rows) == 10, priority="disruption (books within cap, then lowest average disruption), then books with BEAR in band, then geo alignment, then vertical alignment", rows=rows), open(os.path.join(OUT, "results.json"), "w"), indent=1)
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "results.csv"), index=False)
    print(pd.DataFrame(rows).round(1).to_string())
if rows and len(rows) == 10:   # Nov 12: merge into the dashboard file automatically (replaces this segment's rows); publishing the file to the dashboard dataset 'ranking_matrix' is the next step (Claude)
    _res = json.load(open(os.path.join(OUT, "results.json"))); _f = os.path.join(HERE, "test_runs", "ranking_matrix_rows.json")
    _all = json.load(open(_f)) if os.path.exists(_f) else []
    _all = [x for x in _all if x.get("segment") != a.segment] + [dict(segment=a.segment, dbx=_res["dbx"], built_at=_res["built_at"], settings=(" ".join(_res["settings_used"]) if isinstance(_res["settings_used"], list) else _res["settings_used"]), **r) for r in _res["rows"]]
    json.dump(_all, open(_f, "w"), indent=1); print("merged into test_runs/ranking_matrix_rows.json: PUBLISH THIS FILE to the dashboard dataset 'ranking_matrix' (settings: %s)" % (" ".join(_res["settings_used"]) if isinstance(_res["settings_used"], list) else _res["settings_used"]))
print("runs scored:", len(rows), "of 10")
