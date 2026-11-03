"""Builds the run-keyed JSON data files for the published page.
usage: python3 make_page_data.py <run_dir> <segment_key> <iteration> <out_dir> [fullcast_audit.json]
Every row gets run_key = <segment_key>/<iteration>, so many runs can sit in one dataset."""
import sys, json, os, datetime, pandas as pd, numpy as np
run, seg, it, out = sys.argv[1:5]
audit = sys.argv[5] if len(sys.argv) > 5 else None
rk = f"{seg}/{it}"
os.makedirs(out, exist_ok=True)
def rows(df):
    df = df.replace({np.nan: None})
    r = df.to_dict("records")
    idc = next((c for c in ("hierarchy_id", "account_id", "book") if c in df.columns), None)
    for x in r:
        x["run_key"] = rk
        if idc: x["rk_id"] = f"{rk}|{x[idc]}"
    return r
def dump(name, r):
    json.dump(r, open(f"{out}/{name}.json", "w"), separators=(",", ":"), default=str)
    print(name, len(r), os.path.getsize(f"{out}/{name}.json"))
b = pd.read_csv(f"{run}/book_summary.csv"); dump("books", rows(b))
hc = ["hierarchy_id","fy27_book","accounts","bear","customer","step3_forced","step4_hard_lock","step5_release","step7_soft_lock","final_outcome"]
dump("hierarchies", rows(pd.read_csv(f"{run}/hierarchy_trace.csv")[hc]))
ac = ["account_id","role","customer","account_bear","billing_state","hierarchy_outcome","account_outcome","fy27_book","book_after_locks"]
dump("accounts", rows(pd.read_csv(f"{run}/account_makeup.csv")[ac]))
mf = f"{run}/mixed_hierarchies_flagged.csv"
mx = pd.read_csv(mf) if os.path.exists(mf) else pd.DataFrame()
dump("mixed", rows(mx) if len(mx) else [])
meta = json.load(open(f"{run}/run_meta.json")); P = meta.get("params", meta)
runrow = {"run_key": rk, "segment": seg, "segment_label": P.get("segment_name"), "iteration": it,
          "retained_target": P.get("retained_target"), "disruption_cap": P.get("disruption_cap"), "bear_band": P.get("bear_band"),
          "overrides": " ".join(P.get("_overrides") or []) or "none",
          "iteration_date": datetime.date.fromtimestamp(os.path.getmtime(f"{run}/run_meta.json")).isoformat()}
dump("runs", [runrow])
gp = f"{run}/data_gaps.csv"
if os.path.exists(gp):
    g = pd.read_csv(gp).replace({np.nan: None}); gr = g.to_dict("records")
    for i, x in enumerate(gr): x["run_key"] = rk; x["rk_id"] = f"{rk}|{i:02d}"
    dump("data_gaps", gr)
lp = f"{run}/fullcast_lock_upload.csv"
if os.path.exists(lp):
    lk0 = pd.read_csv(lp, keep_default_na=False)
    lr = lk0.to_dict("records")
    for i, x in enumerate(lr): x["run_key"] = rk; x["rk_id"] = f"{rk}|{i:05d}"
    dump("locks", lr)
if audit:
    A = json.load(open(audit)); lk = pd.read_csv(f"{run}/fullcast_lock_upload.csv")
    locked = lk.groupby("book_node").size(); hard = lk[lk.lock_type == "Hard"].groupby("book_node").size()
    bi = b.set_index("book"); ar = []
    for name, (nid, acc, bear, metric) in A["nodes"].items():
        r = bi.loc[name] if name in bi.index else None
        reg = None if r is None else r["region"]
        ar.append({"run_key": rk, "book": name, "node_id": nid, "region": reg, "locked_in_file": int(locked.get(name, 0)),
                   "hard_in_file": int(hard.get(name, 0)), "accounts_in_fullcast": acc,
                   "extra_in_fullcast": acc - int(locked.get(name, 0)), "exact_match": acc == int(locked.get(name, 0)),
                   "bear_fullcast": bear, "bear_metric": metric, "target": None if r is None else float(r["region_target_bear"]),
                   "new_book": None if r is None or pd.isna(r["new_book"]) else r["new_book"], "rk_id": f"{rk}|{name}", "audited": A["audited"], "data_state": A["data_state"]})
    for x in ar:
        x["bear_vs_target"] = None if not x["target"] else x["bear_fullcast"] / x["target"] - 1
    dump("audit_books", ar)
