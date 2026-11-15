"""Builds the run-keyed JSON data files for the published page.
usage: python3 make_page_data.py <run_dir> <segment_key> <iteration> <out_dir> [fullcast_audit.json]
Lock audit (Nov 3): when the audit json is passed and <run_dir>/fullcast_accounts.json exists, the run also gets
lock_audit_<seg>_<it>.json (one row per book: hard_ok, soft_ok, missing, extra_pinned, extra_unpinned) and
lock_findings_<seg>_<it>.json (one row per missing / extra / unassigned account). fullcast_accounts.json is
{"<book node name>": [[account_id, account_name, named_type], ...], "_unassigned": [[id, name, named_type], ...]}
optional "_missing_names": {account_id: name} for locked accounts not in Fullcast (names come from Salesforce),
taken from the Fullcast list_accounts call per book node at audit time (named_type "Named Account" = pinned, empty = unpinned).
Every row gets run_key = <segment_key>/<iteration>.
Since Nov 2 the three row-level files are written per run, named <kind>_<segment>_<iteration>.json
(accounts_mm_ca_run8.json, hierarchies_..., locks_...), so each stays far under the page's 8 MiB file limit
and a new run never touches an earlier run's files. Upload each as its own dataset (id = file name without .json)
and register the run on the page (run list and loader line). books, mixed, runs, data_gaps and audit_books keep
their shared names (one row set per run, merged on the page side as before)."""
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
SHARDS = []   # page shard names written by this run (one entry each in the page's SEG_SHARDS, three loader spans each)
MAX_PART = 6 * 1024 * 1024   # the page loads files up to about 8 MiB; larger row sets are split into parts (Nov 3: MM US is far bigger than the older segments)
NPARTS = 1   # same number of parts for hierarchies, accounts and locks, so the page's loader lines (kind_shard) always exist; set below from the biggest of them
def dump_kind(kind, r):
    """writes <kind>_<seg>_<it>.json, or <kind>_<seg>_<it>_p1.json, _p2 ... when the rows would exceed MAX_PART"""
    n = NPARTS
    if n == 1:
        dump(f"{kind}_{seg}_{it}", r); SHARDS.append(f"{seg}_{it}"); return
    step = -(-len(r) // n)
    for i in range(n): dump(f"{kind}_{seg}_{it}_p{i + 1}", r[i * step:(i + 1) * step]); SHARDS.append(f"{seg}_{it}_p{i + 1}")
b = pd.read_csv(f"{run}/book_summary.csv")
# ---- flag ids: the items behind each flag, rebuilt from the run CSVs (book-level flags have no ids) ----
_ht = pd.read_csv(f"{run}/hierarchy_trace.csv"); _am = pd.read_csv(f"{run}/account_makeup.csv")
_mf = f"{run}/mixed_hierarchies_flagged.csv"; _mx = pd.read_csv(_mf) if os.path.exists(_mf) else pd.DataFrame(columns=["hierarchy_id", "book"])
_pm = json.load(open(f"{run}/run_meta.json")); _pp = _pm.get("params", _pm); _pct = _pp.get("big_hier_pct", 0.25)
_f27 = b.set_index("book")["fy27_bear"].to_dict()
_bk = _ht.set_index("hierarchy_id")["fy27_book"].to_dict()
def _ids(v): return " | ".join(sorted(set(map(str, v))))
def _by(df, col):
    return df.groupby(col).apply(lambda g: _ids(g.iloc[:, 0]), include_groups=False).to_dict() if len(df) else {}
_big = _ht[(_ht.step4_hard_lock.isin(["GT", "Hard lock"])) & (_ht.bear > _ht.fy27_book.map(lambda x: _pct * max(_f27.get(x, 1), 1)))]
_rel = _ht[_ht.step5_release == "Released"]
_am["parent_book"] = _am.hierarchy_id.map(_bk)
_chi = _am[(_am.role == "Child") & _am.parent_book.notna() & (_am.fy27_book != _am.parent_book)]
_orp = _am[_am.parent_book.isna()]
_gt_ids = _big.groupby("fy27_book").hierarchy_id.apply(_ids).to_dict()
_rel_ids = _rel.groupby("fy27_book").hierarchy_id.apply(_ids).to_dict()
_chi_ids = _chi.groupby("fy27_book").account_id.apply(_ids).to_dict()
_orp_ids = _orp.groupby("fy27_book").account_id.apply(_ids).to_dict()
_mx_ids = _mx.groupby("book").hierarchy_id.apply(_ids).to_dict() if len(_mx) else {}
b["ids_gt_account_size"] = b.book.map(_gt_ids).fillna("")
b["ids_bear_customer_edge"] = b.book.map(_rel_ids).fillna("")
b["ids_children_other_book"] = b.book.map(_chi_ids).fillna("")
b["ids_orphan_children"] = b.book.map(_orp_ids).fillna("")
b["ids_mixed_quebec"] = b.book.map(_mx_ids).fillna("")
dump("books", rows(b))
hc = ["hierarchy_id","fy27_book","accounts","bear","customer","step3_forced","step4_hard_lock","step5_release","step7_soft_lock","final_outcome"]
_h = pd.read_csv(f"{run}/hierarchy_trace.csv")
hc += [c for c in ("family_lock_reason", "lock_not_honored") if c in _h.columns]
hc += [c for c in ("vertical", "cell", "vert_aligned_txt", "no_vertical") if c in _h.columns]   # Nov 3: MM US cell, vertical and left-out columns (absent for older segments)
_hrows = rows(_h[hc])
ac = ["account_id","role","customer","account_bear","billing_state","hierarchy_outcome","account_outcome","fy27_book","book_after_locks"]
ac += [c for c in ("account_lock_reason", "family_lock_reason", "lock_honored") if c in _am.columns]
_arows = rows(_am[ac])
NPARTS = max(1, -(-max(len(json.dumps(_hrows, separators=(",", ":"), default=str).encode()), len(json.dumps(_arows, separators=(",", ":"), default=str).encode())) // MAX_PART))
dump_kind("hierarchies", _hrows); dump_kind("accounts", _arows)
mf = f"{run}/mixed_hierarchies_flagged.csv"
mx = pd.read_csv(mf) if os.path.exists(mf) else pd.DataFrame()
dump("mixed", rows(mx) if len(mx) else [])
meta = json.load(open(f"{run}/run_meta.json")); P = meta.get("params", meta)
runrow = {"run_key": rk, "segment": seg, "segment_label": P.get("segment_name"), "iteration": it,
          "retained_target": P.get("retained_target"), "disruption_cap": P.get("disruption_cap"), "bear_band": P.get("bear_band"),
          "rules_version": meta.get("rules_version") or "legacy", "overrides": " ".join(P.get("_overrides") or []) or "none",
          "iteration_date": datetime.date.fromtimestamp(os.path.getmtime(f"{run}/run_meta.json")).isoformat()}
_sp = f"{run}/stage.json"
if os.path.exists(_sp):
    _st = json.load(open(_sp)); runrow.update(stage=_st["stage"], stage_note=_st.get("stage_note", ""), stage_pending=bool(_st.get("pending")), cancelled=bool(_st.get("cancelled")), audit_done=bool(_st.get("audit_done")))
dump("runs", [runrow])
gp = f"{run}/data_gaps.csv"
if os.path.exists(gp):
    g = pd.read_csv(gp).replace({np.nan: None}); gr = g.to_dict("records")
    for i, x in enumerate(gr): x["run_key"] = rk; x["rk_id"] = f"{rk}|{i:02d}"
    dump("data_gaps", gr)
    gq = f"{run}/data_gap_rows.csv"   # Nov 5: rows behind each data-gap check (account id, ult parent id) for the page drill-down; one small file per run
    if os.path.exists(gq):
        gx = pd.read_csv(gq, dtype=str, keep_default_na=False).to_dict("records")
        for i, x in enumerate(gx): x["run_key"] = rk; x["rk_id"] = f"{rk}|{i}"
        dump(f"gap_rows_{seg}_{it}", gx)
lp = f"{run}/fullcast_lock_upload.csv"
if os.path.exists(lp):
    lk0 = pd.read_csv(lp, keep_default_na=False)
    lr = lk0.to_dict("records")
    for i, x in enumerate(lr): x["run_key"] = rk; x["rk_id"] = f"{rk}|{i:05d}"
    dump_kind("locks", lr)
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
    # Nov 14: Carve-Fullcast Proposal Review rows, built here with the audit so the tab fills for every audited run. Everything comes from this run's own folder
    # (its book_summary.csv, its fullcast_audit.json, and the DBX and Book Index recorded in its run_meta), never from another run. Shared dataset fc_review_rows, merged by run_key on upload.
    _in = (_pm.get("inputs") or {}) if isinstance(_pm, dict) else {}
    _fcr = []
    for name, (nid, acc, bear, metric) in A["nodes"].items():
        if name not in bi.index: continue   # a Fullcast node with no book in this run's Book Index is not a book of the run
        r = bi.loc[name]
        _fcr.append({"run_key": rk, "book": name, "geo": r["region"], "vertical": (r["book_vertical"] if "book_vertical" in bi.columns and isinstance(r["book_vertical"], str) else ""),
                     "balance_group": (r["cell"] if "cell" in bi.columns and isinstance(r["cell"], str) and r["cell"] else r["region"]),
                     "fc_bear": bear, "fc_accounts": acc, "audited": A["audited"], "data_state": A["data_state"], "plan": A.get("plan", "FY28 Master Carve"),
                     "dbx_file": _in.get("dbx_file"), "book_index_source": _pm.get("book_index_source") if isinstance(_pm, dict) else None, "rk_id": f"{rk}|{name}"})
    try:   # Nov 14: account-level Fullcast figures (customer, alignment, ultimate-parent disruption, locked families) from the audit-time snapshot; same field names as the Carve-Vibe book rows
        import make_fc_proposal_rows as _mf
        _o, _m = _mf.build(run, A["nodes"])
        if _o:
            for x in _fcr: x.update(_o.get(x["book"], {})); x.update(_m)
    except Exception as _e: print("fc proposal rows skipped:", _e)
    dump("fc_review_rows", _fcr)
_fa = f"{run}/fullcast_accounts.json"
if audit and os.path.exists(_fa):
    FA = json.load(open(_fa)); LK = pd.read_csv(f"{run}/fullcast_lock_upload.csv", keep_default_na=False)
    bi2 = b.set_index("book"); la, lf = [], []
    for name in A["nodes"]:
        accs = {a[0]: a for a in FA.get(name, [])}
        mine = LK[LK.book_node == name]; ids = set(mine.account_id)
        pres = mine[mine.account_id.isin(accs)]; miss = mine[~mine.account_id.isin(accs)]
        ext = [a for i, a in accs.items() if i not in ids]
        ep = [a for a in ext if a[2] == "Named Account"]; eu = [a for a in ext if a[2] != "Named Account"]
        la.append({"run_key": rk, "rk_id": f"{rk}|{name}", "book": name, "region": None if name not in bi2.index else bi2.loc[name, "region"],
                   "hard_ok": int((pres.lock_type == "Hard").sum()), "soft_ok": int((pres.lock_type == "Soft").sum()),
                   "missing": len(miss), "extra_pinned": len(ep), "extra_unpinned": len(eu)})
        for r in miss.itertuples(): lf.append({"kind": "missing", "account_id": r.account_id, "account_name": FA.get("_missing_names", {}).get(r.account_id), "book": name, "lock_type": r.lock_type})
        for a in ep: lf.append({"kind": "extra_pinned", "account_id": a[0], "account_name": a[1], "book": name})
        for a in eu: lf.append({"kind": "extra_unpinned", "account_id": a[0], "account_name": a[1], "book": name})
    for a in FA.get("_unassigned", []): lf.append({"kind": "unassigned", "account_id": a[0], "account_name": a[1], "book": None})
    for i, x in enumerate(lf): x["run_key"] = rk; x["rk_id"] = f"{rk}|{i:05d}"
    dump(f"lock_audit_{seg}_{it}", la); dump(f"lock_findings_{seg}_{it}", lf)
print("PAGE SHARDS to add to SEG_SHARDS (each needs a loader span per kind):", sorted(set(SHARDS)))
