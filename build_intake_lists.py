#!/usr/bin/env python3
"""Nov 17: rebuilds the dashboard dataset intake_lists (../intake_lists.json) for the Intake tab checks.
Rows: dbx / book_index (files in ../../DBX csv with modified time), dbx_lockcol (Hard Lock header names + column letters for the newest 4 DBX files),
seg_lock (each segment's hard_lock_rules.columns), seg_param (each segment's settings values, same text format as run_inputs, for the settings-drift line).
Run: python3 build_intake_lists.py   then Claude publishes ../intake_lists.json to the dataset intake_lists."""
import os, csv, json, glob, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, "..", "..", "DBX csv"); now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
def L(i):
    s = ""; i += 1
    while i: i, m = divmod(i - 1, 26); s = chr(65 + m) + s
    return s
mt = lambda f: datetime.datetime.fromtimestamp(os.path.getmtime(f)).strftime("%Y-%m-%d %H:%M")
rows = []; files = sorted(os.listdir(D))
dbx = [f for f in files if f.endswith(".csv") and "DBX" in f]; bi = [f for f in files if f.endswith(".csv") and ("Book Index" in f or "Book Mapping" in f)]
for kind, lst in (("dbx", dbx), ("book_index", bi)):
    for f in lst:
        p = os.path.join(D, f); rows.append(dict(rk_id=kind + "|" + f, kind=kind, name=f, size_mb=round(os.path.getsize(p) / 1e6, 1), modified=mt(p), refreshed=now))
for f in sorted(dbx, key=lambda f: os.path.getmtime(os.path.join(D, f)))[-4:]:
    r = csv.reader(open(os.path.join(D, f), encoding="utf-8-sig", newline="")); next(r); h = [" ".join(c.split()) for c in next(r)]
    for i, c in enumerate(h):
        if c.startswith("Hard Lock") or "Hardlock" in c: rows.append(dict(rk_id=f"lock|{f}|{L(i)}", kind="dbx_lockcol", dbx=f, column=c, letter=L(i), refreshed=now))
pc = lambda v: f"{v * 100:g}%"
PAR = [("retained_target", "Retained target", pc), ("disruption_cap", "Disruption cap", pc), ("bear_band", "BEAR band", pc), ("ranking", "Ranking", str), ("customer_rule", "Customer rule", str)]
for p in sorted(glob.glob(os.path.join(HERE, "segments", "*.json"))):
    b = os.path.basename(p)[:-5]
    if "_pre_" in b or "scratch" in b or "fullcast_nodes" in b: continue
    s = json.load(open(p)); P = s.get("params", {})
    for c in (s.get("hard_lock_rules") or {}).get("columns", []): rows.append(dict(rk_id=f"seglock|{b}|{c}", kind="seg_lock", segment=b, column=c, refreshed=now))
    for k, lab, fn in PAR:
        if k in P and P[k] is not None: rows.append(dict(rk_id=f"par|{b}|{k}", kind="seg_param", segment=b, key=k, label=lab, value=fn(P[k]), refreshed=now))
json.dump(rows, open(os.path.join(HERE, "..", "intake_lists.json"), "w"), indent=1); print(len(rows), "rows ->", os.path.abspath(os.path.join(HERE, "..", "intake_lists.json")))
