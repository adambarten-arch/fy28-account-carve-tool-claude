"""Page data for a Carve-Vibe run (Nov 4). usage: python3 make_vibe_page_data.py <run_dir> <segment_key> <iteration> <out_dir>
Writes vibe_<segment>_<iteration>.json: one small file (books, cells, summary, settings used, stage). Carve-Vibe has its own stages
(1 Plan saved, 2 Built, 3 Proposal review, 4 Compared with Fullcast, 5 Complete); the stage lives in <run_dir>/vibe_stage.json
({"stage": 3, "note": "..."}), default 3 for a freshly built run. Carve-Vibe is never pushed to Fullcast; the only Fullcast use is the
later comparison file vibe_compare_<segment>_<iteration>.json (made after the Carve - Fullcast run is pushed and audited)."""
import sys, json, os, math, datetime, pandas as pd, numpy as np
run, seg, it, out = sys.argv[1:5]
os.makedirs(out, exist_ok=True)
STAGES = ["Plan saved", "Built", "Proposal review", "Compared with Fullcast", "Complete"]
meta = json.load(open(f"{run}/run_meta.json")); bs = pd.read_csv(f"{run}/engine_book_summary.csv"); pl = pd.read_csv(f"{run}/engine_placement.csv")
st = json.load(open(f"{run}/vibe_stage.json")) if os.path.exists(f"{run}/vibe_stage.json") else {"stage": 3, "note": "Built, not pushed (Carve-Vibe is never pushed); waiting on your review"}
P, ep = meta["params"], meta.get("engine_params", {})
# Nov 11: left-out families (no vertical) stay in their FY27 book and count in that book's totals. Runs built before Nov 11 left them out of the
# summary (proposed_book blank); add them back here so every run shows the same basis. Newer runs already include them (idempotent).
# Nov 11 (later): these are now "No usable vertical" families. Runs built from now on treat them like "no usable geography" (kept for the retained floor, else placed to fill the
# largest gap), so they carry a proposed book. Older runs left them in their FY27 book ("Left out (no vertical)"); both are listed here.
LO = pl[pl.outcome.astype(str).str.startswith("Left out") | pl.placement_class.astype(str).isin(["No usable vertical", "No usable geography"])].copy()
# Nov 11 (later): "Missing attribute" list = families with no usable vertical, no usable geography, or both (engine floaters; older runs: left-out families too)
_regs = set((meta.get("book_index") or {}).values())
_tr = pd.read_csv(f"{run}/hierarchy_trace.csv", usecols=lambda c: c in ("hierarchy_id", "acct_geo", "no_vertical")).drop_duplicates("hierarchy_id").set_index("hierarchy_id")
def _miss(h):
    if h in _tr.index:
        g_bad = str(_tr.at[h, "acct_geo"]) not in _regs
        v_bad = ("no_vertical" in _tr.columns) and str(_tr.at[h, "no_vertical"]) == "Yes"
    else: g_bad = v_bad = False
    return "No Usable Geo/Vert" if (g_bad and v_bad) else ("No Usable Vert" if v_bad else ("No Usable Geo" if g_bad else ""))
LO["missing"] = [_miss(h) for h in LO.hierarchy_id]
LO.loc[(LO.missing == "") & LO.placement_class.astype(str).eq("No usable vertical"), "missing"] = "No Usable Vert"
LO.loc[(LO.missing == "") & LO.placement_class.astype(str).eq("No usable geography"), "missing"] = "No Usable Geo"
LO.loc[(LO.missing == "") & LO.outcome.astype(str).str.startswith("Left out"), "missing"] = "No Usable Vert"
LO["old"] = LO.proposed_book.isna() | LO.proposed_book.astype(str).eq("")
LO["bk"] = np.where(LO.old, LO.current_book, LO.proposed_book)
for c_ in ("leftout_hierarchies", "leftout_accounts", "leftout_bear", "leftout_customer_families"): bs[c_] = 0.0
_ix = bs.set_index("book").index
for bk_, g_ in LO.groupby("bk"):
    if bk_ not in set(bs.book): continue
    i_ = bs.index[bs.book == bk_][0]; o_ = g_[g_.old]
    bs.loc[i_, ["leftout_hierarchies", "leftout_accounts", "leftout_bear", "leftout_customer_families"]] = [len(g_), g_.accounts.sum(), g_.hierarchy_bear.sum(), g_.customer.sum()]
    if len(o_):
        bs.loc[i_, "proposed_hierarchies"] += len(o_); bs.loc[i_, "proposed_accounts"] += o_.accounts.sum(); bs.loc[i_, "proposed_bear"] += o_.hierarchy_bear.sum()
        bs.loc[i_, "proposed_customer_families"] += o_.customer.sum(); bs.loc[i_, "stays"] += len(o_); bs.loc[i_, "moved_out"] -= len(o_)
        bs.loc[i_, "bear_vs_target"] = bs.loc[i_, "proposed_bear"] / bs.loc[i_, "target_bear"] - 1 if bs.loc[i_, "target_bear"] else np.nan
        bs.loc[i_, "bear_in_band"] = bool(bs.loc[i_, "bear_band_low"] <= bs.loc[i_, "proposed_bear"] <= bs.loc[i_, "bear_band_high"])
        tf_ = bs.loc[i_, "target_customer_families"]
        bs.loc[i_, "customer_families_vs_target"] = bs.loc[i_, "proposed_customer_families"] / tf_ - 1 if tf_ else np.nan
        bs.loc[i_, "customer_families_in_band"] = bool(bs.loc[i_, "customer_families_band_low"] <= bs.loc[i_, "proposed_customer_families"] <= bs.loc[i_, "customer_families_band_high"])
        n0_ = bs.loc[i_, "fy27_hierarchies"]; bs.loc[i_, "disruption_pct"] = (bs.loc[i_, "moved_out"] / n0_) if n0_ else np.nan
        bs.loc[i_, "within_disruption_cap"] = bool((not n0_) or bs.loc[i_, "moved_out"] / n0_ <= bs.loc[i_, "disruption_cap"] + 1e-9)
for c_ in ("bear_in_band", "customer_families_in_band", "within_disruption_cap"): bs[c_] = bs[c_].astype(bool)
b = bs[bs.target_bear == bs.target_bear].copy()
def clean(v):
    if isinstance(v, (np.floating, float)): return None if (v != v or math.isinf(v)) else round(float(v), 4)
    if isinstance(v, (np.integer,)): return int(v)
    if isinstance(v, (np.bool_,)): return bool(v)
    return v
cols = ["book", "balance_group", "fy27_hierarchies", "proposed_hierarchies", "proposed_bear", "target_bear", "bear_vs_target", "bear_in_band",
        "proposed_customer_families", "target_customer_families", "customer_families_vs_target", "customer_families_in_band", "hard_locked",
        "moved_in", "moved_out", "disruption_pct", "within_disruption_cap", "constrained", "mega_family_book", "mismatch_kept", "other_vertical", "neighbor_region",
        "proposed_accounts", "target_accounts", "leftout_hierarchies", "leftout_accounts", "leftout_bear", "leftout_customer_families"]
cols += [c for c in ("vertical_aligned_fam_pct", "geo_aligned_fam_pct", "geo_vert_aligned_fam_pct") if c in b.columns]   # Nov 12: aggregated-family alignment pair (a family counts when any of its accounts matches; denominator = the book's hierarchies)
books = [{c: clean(r[c]) for c in cols} for r in b.to_dict("records")]
_left = pl[pl.outcome.astype(str).str.startswith("Leaves segment")].groupby("current_book").size().to_dict()   # Nov 14: families forced out of the segment (part of Disrupted); shown as "Left segment"
for _bk in books: _bk["left_segment"] = int(_left.get(_bk["book"], 0))
_ret = pl[pl.outcome.astype(str).str.startswith("Retained") & (pl.proposed_book == pl.current_book)].groupby("current_book").size().to_dict()   # Nov 14: "Retained (ranked)" = families kept in their FY27 book by the ranking to hold the retained floor (not hard-locked)
for _bk in books: _bk["retained_ranked"] = int(_ret.get(_bk["book"], 0))
# Proposal Review tile (Nov 4): per-book account-level figures for the sheet view (customer accounts and BEAR, FY27 current / disrupted / locked
# accounts, geo and vertical alignment). Account counts come from engine_account_placement.csv; customer flag from account_makeup.csv;
# a family's own cell (vertical|region) from engine_placement.csv. The page works out the three "% from average" bases itself.
ap = pd.read_csv(f"{run}/engine_account_placement.csv")
mk = pd.read_csv(f"{run}/account_makeup.csv", usecols=["account_id", "customer"]).drop_duplicates("account_id")
ap = ap.merge(mk, on="account_id", how="left").merge(pl[["hierarchy_id", "balance_group"]].drop_duplicates("hierarchy_id"), on="hierarchy_id", how="left")
ap.loc[ap.proposed_book.isna() & ap.outcome.astype(str).str.startswith("Left out"), "proposed_book"] = ap.fy27_book   # older runs: left-out (no usable vertical) families stay in their FY27 book
_pc = pl.drop_duplicates("hierarchy_id").set_index("hierarchy_id").customer
ap["is_cust"] = np.where(ap.customer.isna(), ap.hierarchy_id.map(_pc).fillna(0).astype(float) > 0, ap.customer.astype(str).str.lower().eq("customer"))   # Nov 11: incoming and out-of-book family members are not in account_makeup; they take their family's customer flag
ap["is_cust"] = ap.is_cust.astype(bool)
ap["cell_v"] = ap.balance_group.astype(str).str.split("|").str[0]; ap["cell_r"] = ap.balance_group.astype(str).str.split("|").str[-1]
by_prop = {k: g for k, g in ap[ap.proposed_book.notna()].groupby("proposed_book")}; by_cur = {k: g for k, g in ap[ap.fy27_book.notna()].groupby("fy27_book")}
for bk in books:
    nm, bg = bk["book"], str(bk["balance_group"]); bv, br = bg.split("|")[0], bg.split("|")[-1]
    g = by_prop.get(nm); c = by_cur.get(nm)
    if g is not None and len(g):
        cu = g[g.is_cust]; known = g[g.balance_group.notna()]
        bk["cust_accounts"] = int(len(cu)); bk["cust_bear"] = round(float(cu.account_bear.sum()), 2)
        n = max(len(known), 1); bk["vert_align"] = round(float((known.cell_v == bv).sum() / n), 4); bk["geo_align"] = round(float((known.cell_r == br).sum() / n), 4)
        bk["geo_vert_align"] = round(float(((known.cell_v == bv) & (known.cell_r == br)).sum() / n), 4)
    if c is not None and len(c):
        bk["fy27_accounts"] = int(len(c)); bk["disrupted_accounts"] = int((c.proposed_book != nm).sum()); bk["locked_accounts"] = int(c.outcome.astype(str).str.startswith("Hard lock").sum())
cells = []
for g, s in b.groupby("balance_group"):
    cells.append(dict(cell=g, books=int(len(s)), bear_in=int(s.bear_in_band.sum()), fam_in=int(s.customer_families_in_band.sum()), constrained=int(s.constrained.sum()), mega=int(s.mega_family_book.sum())))
cls = pl.placement_class.fillna("").value_counts().to_dict()
summary = dict(books=int(len(b)), bear_in=int(b.bear_in_band.sum()), fam_in=int(b.customer_families_in_band.sum()), within_cap=int(b.within_disruption_cap.sum()),
               constrained=int(b.constrained.sum()), mega_books=int(b.mega_family_book.sum()), bear_over10=int((b.bear_vs_target.abs() > 0.10).sum()),
               placement_classes=cls, families_placed=int(pl.proposed_book.fillna("").ne("").sum()), outcomes=pl.outcome.value_counts().to_dict())
flags = []
for r in b.to_dict("records"):
    f = []
    if r["mega_family_book"]: f.append("Mega family, audit")
    if r["constrained"] and not r["bear_in_band"]: f.append("Constrained")
    if not r["within_disruption_cap"]: f.append("Over cap")
    if not r["bear_in_band"] and not r["constrained"]: f.append("BEAR out of band")   # Nov 11: a mega-family book is flagged out of band like any other (and keeps its Mega family flag)
    if f: flags.append(dict(book=r["book"], cell=r["balance_group"], bear_vs_target=clean(r["bear_vs_target"]), fam_vs_target=clean(r["customer_families_vs_target"]), disruption_pct=clean(r["disruption_pct"]), flags=f))
settings = dict(bear_band=P["bear_band"], disruption_cap=P["disruption_cap"], customer_rule=P["customer_rule"], cust_threshold=P["cust_threshold"],
                w_bear=ep.get("w_bear"), w_fam=ep.get("w_fam"), fam_band=ep.get("fam_band"), cross_region=ep.get("cross_region"), trade_vertical=ep.get("trade_vertical"), adjacency=ep.get("adjacency"), align_basis=ep.get("align_basis", "accounts"), geo_align_goal_fam=ep.get("geo_align_goal_fam"), vert_align_goal_fam=ep.get("vert_align_goal_fam"), geo_align_goal=ep.get("geo_align_goal"), vert_align_goal=ep.get("vert_align_goal"))
leftout = [dict(hierarchy_id=r.hierarchy_id, customer=("Customer" if int(r.customer) else "Prospect"), accounts=int(r.accounts), bear=round(float(r.hierarchy_bear), 2), fy27_book=(r.current_book if isinstance(r.current_book, str) else ""),
                 proposed_book=(r.bk if isinstance(r.bk, str) else ""), missing=r.missing,
                 result=("Placed to fill the largest gap" if (str(r.outcome).startswith("Placed") and r.bk != r.current_book) else ("Retained to meet the retained floor" if str(r.outcome).startswith("Retained") else "Stayed in FY27 book")))
           for r in LO.sort_values("hierarchy_bear", ascending=False).itertuples()]
summary["leftout_in_totals"] = True; summary["leftout_families"] = len(leftout); summary["leftout_bear"] = round(float(LO.hierarchy_bear.sum()), 2)
# Nov 11: split hierarchies = families whose accounts are booked in more than one FY27 book (children booked differently from the parent). The engine places every
# family whole, so the proposal puts each one in a single book. Counts match the "Hierarchy split across books" data check.
_ap = pd.read_csv(f"{run}/engine_account_placement.csv", usecols=["account_id", "hierarchy_id", "role", "fy27_book"])
_par = _ap[_ap.role == "Parent"].drop_duplicates("hierarchy_id").set_index("hierarchy_id").fy27_book
_pl1 = pl.drop_duplicates("hierarchy_id").set_index("hierarchy_id")
splits = []
for _h, _g in _ap.dropna(subset=["fy27_book"]).groupby("hierarchy_id"):
    if _g.fy27_book.nunique() < 2 or _h not in _pl1.index: continue
    _pb = _par.get(_h); _pb = _pb if isinstance(_pb, str) else ""
    _oth = _g[_g.fy27_book != _pb].fy27_book.value_counts()
    _r = _pl1.loc[_h]; _prop = _r.proposed_book if isinstance(_r.proposed_book, str) and _r.proposed_book else (_r.current_book if isinstance(_r.current_book, str) else "")
    splits.append(dict(hierarchy_id=_h, customer=("Customer" if int(_r.customer) else "Prospect"), accounts=int(_r.accounts), bear=round(float(_r.hierarchy_bear), 2),
                       parent_book=_pb, child_books="; ".join(f"{b} ({n})" for b, n in _oth.items()), proposed_book=_prop))
# Nov 11 (account tests): families where accounts were excluded (fail FY28 segment or billing country) or split from a failing parent, from split_accounts.csv
_sa = f"{run}/split_accounts.csv"
if os.path.exists(_sa):
    _s = pd.read_csv(_sa); _by = {r["hierarchy_id"]: r for r in splits}
    for _h, _g in _s.groupby("hierarchy_id"):
        if _h not in _pl1.index: continue
        _tests = "; ".join(f"{n} fail {t.lower() if t != 'FY28 segment' else 'FY28 segment'}" if not t.startswith("Parent") else f"{n} (parent fails)" for t, n in _g.failed_test.value_counts().items())
        _src = _g.family_source.iloc[0]
        _flag = (f"Retained as its own unit: {_g.failed_test.iloc[0].lower()}" if _src == "Split from failing parent" else f"Excluded: {_tests}")
        if _h in _by: _row = _by[_h]
        else:
            _r = _pl1.loc[_h]; _pb = ""; _prop = _r.proposed_book if isinstance(_r.proposed_book, str) and _r.proposed_book else (_r.current_book if isinstance(_r.current_book, str) else "")
            _row = dict(hierarchy_id=_h, customer=("Customer" if int(_r.customer) else "Prospect"), accounts=int(_r.accounts), bear=round(float(_r.hierarchy_bear), 2), parent_book=_pb, child_books="", proposed_book=_prop)
            splits.append(_row)
        _row.update(excluded=int(len(_g)) if _src != "Split from failing parent" else 0, excluded_bear=round(float(_g.account_bear.sum()), 2) if _src != "Split from failing parent" else 0.0,
                    flag=_flag, source=_src)
    summary["excluded_accounts"] = int((_s.family_source != "Split from failing parent").sum()); summary["split_units"] = int((_s.family_source == "Split from failing parent").groupby(_s.hierarchy_id).any().sum())
splits.sort(key=lambda x: -x["bear"])
summary["split_families"] = len(splits)
doc = dict(run_key=f"{seg}/{it}", segment=seg, iteration=it, method="vibe", stages=STAGES, stage=st["stage"], stage_name=STAGES[st["stage"] - 1], stage_note=st.get("note", ""),
           inputs=meta.get("inputs", {}), settings=settings, summary=summary, cells=sorted(cells, key=lambda x: x["cell"]), books=books, flags=flags, leftout=leftout, splits=splits,
           generated=datetime.date.today().isoformat())
fn = f"{out}/vibe_{seg}_{it}.json"
json.dump(doc, open(fn, "w"), separators=(",", ":"), default=str)
print(fn, os.path.getsize(fn), "books", len(books), "flags", len(flags), "cells", len(cells))
