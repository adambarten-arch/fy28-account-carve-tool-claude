#!/usr/bin/env python3
"""FY28 soft-lock build (Option A): rank-and-fill with stratified rule.
Read-only on DBX_27Oct. Writes new files only. Parameters are at the top.
Usage: python3 build_carve.py <dbx_csv> <outdir> [baseline_csv_for_check]
"""
import sys, math, json
import pandas as pd, numpy as np

import argparse, os
ap = argparse.ArgumentParser(description="FY28 carve: soft-lock build. One engine, one settings file per segment.")
ap.add_argument("dbx"); ap.add_argument("out")
ap.add_argument("--segment", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "segments", "mm_ca.json"),
                help="segment settings file (segments/<segment>.json)")
ap.add_argument("--set", nargs="*", action="extend", default=[], metavar="key=value",   # Nov 12: extend, so repeated --set flags accumulate (with plain nargs="*" the last --set silently replaced the earlier ones)
                help="per-iteration overrides of any parameter, e.g. disruption_cap=0.35 bear_band=0.04")
ap.add_argument("--base", default=None, help="optional baseline book_summary.csv for the comparison check")
ap.add_argument("--iteration", default="", help="free-text label stored in run_meta.json")
ap.add_argument("--method", choices=["fullcast","engine"], default="fullcast", help="fullcast = today's process (soft locks, Fullcast places the rest); engine = engine places every hierarchy itself (Nov 3 fork). Default unchanged.")
_a = ap.parse_args()
DBX, OUT, BASE = _a.dbx, _a.out, _a.base
_SEGKEY = os.path.splitext(os.path.basename(_a.segment))[0]
if OUT == "auto":  # new layout: runs/<segment>/<iteration>/ (older runs stay where they are)
    if not _a.iteration: raise SystemExit("out=auto needs --iteration, e.g. --iteration run7")
    OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", _SEGKEY, _a.iteration)
    if os.path.exists(OUT) and os.listdir(OUT): raise SystemExit(f"{OUT} already has files; pick a new --iteration so nothing is overwritten")

# ---------------- parameters: segment settings file + per-iteration overrides ----------------
SEG = json.load(open(_a.segment))
P = dict(SEG["params"])
P.setdefault("customer_rule", "any_account")   # Nov 14 (Adam): "any account" is the default customer rule for every segment
if P["customer_rule"] not in ("any_account", "aggregated"): sys.exit("customer_rule must be any_account or aggregated, got %r" % (P["customer_rule"],))
if P["customer_rule"] == "aggregated" and not P.get("legacy_customer_rule"): sys.exit("STOP: customer_rule=aggregated is retired (Nov 20, Adam). New runs use any_account (an account is a customer when active_acv_usd > 0; a family is a customer when any account in it is). To reproduce an earlier run add --set legacy_customer_rule=true")
P.setdefault("account_tests", True)   # Nov 11: ON by default for every new run: each account is judged on its own FY28 segment and billing country test. --set account_tests=false reproduces the legacy whole-family basis (older runs)
P.setdefault("mega_in_targets", True)   # Nov 11 (Adam): a mega family and its book count in the cell targets; --set mega_in_targets=false reproduces the earlier basis
if "disruption_cap" in P: P["retained_target"] = round(1 - P["disruption_cap"], 10)   # Nov 4: one rule; retention = 1 - disruption cap
_EP_OVR = {}   # Nov 11: engine settings chosen in the dashboard Intake tab (soft-lock ranking, over-band release, rank seed); recorded in run_meta engine_params
_EP_KEYS = {"ranking": str, "release_over_band": bool, "rank_seed": int, "geo_align_goal": float, "vert_align_goal": float, "fam_band": float, "w_bear": float, "w_fam": float, "cross_region": bool, "trade_vertical": bool, "align_basis": str, "geo_align_goal_fam": float, "vert_align_goal_fam": float}   # Nov 12: every engine setting on the intake can now be passed (a blank/none goal = engine default); plan_to_build.py builds the --set list from the saved plan and checks it
for kv in _a.set:
    k, v = kv.split("=", 1)
    if k in _EP_KEYS:
        if k in ("geo_align_goal", "vert_align_goal", "geo_align_goal_fam", "vert_align_goal_fam") and v.strip().lower() in ("", "none", "null"): _EP_OVR[k] = None; continue
        _EP_OVR[k] = (v.lower() in ("1", "true", "yes", "on")) if _EP_KEYS[k] is bool else _EP_KEYS[k](v); continue
    if k not in P: raise SystemExit(f"unknown parameter {k}; known: {sorted(P)}")
    P[k] = type(P[k])(v) if not isinstance(P[k], bool) else v.lower() in ("1", "true", "yes")
if "disruption_cap" in P and not any(kv.split("=",1)[0] == "retained_target" for kv in _a.set):
    P["retained_target"] = round(1 - P["disruption_cap"], 10)   # Nov 5 fix: retention follows an overridden cap unless retained_target is set explicitly
BOOK_INDEX = SEG["book_index"]          # Book Index is the source of truth for book -> region
NEW_BOOKS = SEG["new_books"]            # empty books that count in the target but cannot be locked to
HARD = SEG["hard_lock_rules"]           # SEGMENT SPECIFIC: columns that define golden tickets and first purchases
REGIONS = sorted(set(BOOK_INDEX.values()))
VERT = SEG.get("verticals")             # added Nov 3 (MM US): not None = balance per CELL (vertical x region) and apply the vertical test; None = every older segment, unchanged
BOOK_CELLS = SEG.get("book_cells", {})
def KEY(b):                             # balance key of a book: its region, or "vertical|region" when balancing per cell
    return (BOOK_CELLS[b]["vertical"] + "|" + BOOK_CELLS[b]["region"]) if (VERT and b in BOOK_CELLS) else BOOK_INDEX.get(b, "")
if VERT:
    _pb = []
    if set(BOOK_CELLS) != set(BOOK_INDEX): _pb.append(f"book_cells and book_index list different books: {sorted(set(BOOK_CELLS) ^ set(BOOK_INDEX))[:10]}")
    for _b, _c in BOOK_CELLS.items():
        if _c["vertical"] not in VERT["values"]: _pb.append(f"{_b}: vertical {_c['vertical']!r} not in {VERT['values']}")
        if BOOK_INDEX.get(_b) != _c["region"]: _pb.append(f"{_b}: book_index region {BOOK_INDEX.get(_b)!r} differs from book_cells region {_c['region']!r}")
    if _pb: raise SystemExit("STOP: settings file inconsistent: " + "; ".join(_pb[:10]))
if "columns" in HARD and len(HARD["columns"]) != 1: raise SystemExit(f"STOP: a segment has exactly one hard-lock source column (decided Oct 30); settings list {HARD['columns']}.")
NEWLOCK = "columns" in HARD   # lock rules 2026-10-30: segment hard-lock column(s), segment/country take precedence; older settings keep the legacy rules
P["_rules_version"] = "lock-rules-2026-10-30" if NEWLOCK else "legacy"
P["_segment_file"] = os.path.basename(_a.segment); P["_iteration"] = _a.iteration; P["_overrides"] = _a.set

# ---------------- load ----------------
df = pd.read_csv(DBX, header=1, dtype=str, keep_default_na=False)
df.columns = [c.replace("\n", " ").strip() for c in df.columns]
m = df[df["Book: Name"].str.contains(P["book_filter"]) & ~df["Book: Name"].isin(SEG.get("exclude_books", []))].copy()   # exclude_books: books named in the segment file are ignored (decided Oct 30: SEL_PVT_NA_US_SV)
m["acv"] = pd.to_numeric(m["active_acv_usd"], errors="coerce").fillna(0)
m["bear_acct"] = pd.to_numeric(m["ASA New BEAR (Account Ext)"], errors="coerce").fillna(0)
m["bear_hier"] = pd.to_numeric(m["ASA New BEAR: Hierarchy AGG (Account Ext)"], errors="coerce").fillna(0)
m["uid"] = m["Account: Ult Parent ID"]
if VERT:   # vertical test (Nov 3, MM US): a hierarchy's vertical is the value of the source column on its ULTIMATE PARENT; only the listed values count
    _vc = VERT["source_column"]
    if _vc not in df.columns: raise SystemExit(f"STOP: vertical column {_vc!r} is missing from the DBX file")
    _rawvals = set(df[_vc].str.strip()); _bad = sorted(_rawvals & set(VERT.get("stop_on_raw_values", [])))
    if _bad: raise SystemExit(f"STOP: column {_vc!r} holds raw value(s) {_bad}; the export formula should have mapped them (Passenger Transit to Transportation, Rental and leasing services to Construction)")
    m["vert_raw"] = m[_vc].str.strip()
# Foundational customer rule (all segments): aggregated ACV across the WHOLE ultimate-parent hierarchy (every account
# sharing the Ult Parent ID in the DBX tab, even children booked outside this segment) over cust_threshold = whole hierarchy is a customer.
_all_acv = pd.to_numeric(df["active_acv_usd"], errors="coerce").fillna(0).groupby(df["Account: Ult Parent ID"]).sum()
ACCT = bool(P["account_tests"])
_segv = P["fy28_segment"].split("|")
for _f in (df, m):
    _f["_pass"] = _f["Carving Account Book Segment (Account Id)"].isin(_segv) & (_f["billing_country"] == P["country"])
df["_unit"] = df["Account: Ult Parent ID"]
if ACCT:   # only accounts that pass both tests count; the family total is built from them alone
    _fp_fam = set(m.loc[(m["child/parent"] == "Parent") & ~m["_pass"], "uid"])   # parents in the segment's books that fail a test
    _has_par = set(df.loc[df["child/parent"] == "Parent", "Account: Ult Parent ID"])
    _orph_fam = set(m["uid"]) - _has_par   # Nov 20 (Adam): a family with no parent row in the export has no ultimate parent; its passing children stay together as their own unit
    _fp_fam |= _orph_fam
    _sc = df[df["Account: Ult Parent ID"].isin(_fp_fam) & df["_pass"] & (df["child/parent"] == "Child")]
    df.loc[_sc.index, "_unit"] = _sc["Account: Ult Parent ID"] + "|S"   # Nov 11 (Phase 2): passing children of a failing parent stay in the segment as their own unit
    m["uid"] = df["_unit"].reindex(m.index)
    _dpu = df[df["_pass"]].drop_duplicates("Account: ID")
    _all_acv = pd.to_numeric(_dpu["active_acv_usd"], errors="coerce").fillna(0).groupby(_dpu["_unit"]).sum()
m["acv_hier_all"] = m["uid"].map(_all_acv).fillna(0)
# Nov 4 customer rule "any_account": an account is a customer when its own active ACV is over cust_threshold; a hierarchy is a customer when its parent OR any child is (counts once).
_any_cust = (pd.to_numeric(df["active_acv_usd"], errors="coerce").fillna(0) > P["cust_threshold"]).groupby(df["Account: Ult Parent ID"]).any()
if ACCT:
    _any_cust = (pd.to_numeric(_dpu["active_acv_usd"], errors="coerce").fillna(0) > P["cust_threshold"]).groupby(_dpu["_unit"]).any()
def _lock_text(frame):
    """Non-blank value(s) of the segment hard-lock column(s). Empty, whitespace-only and 0 are not locks. Several columns join in settings order."""
    out = pd.Series("", index=frame.index)
    for c in HARD["columns"]:
        t = frame[c].str.strip(); t = t.where((t != "") & (t != "0"), "")
        if HARD.get("values"): t = t.where(t.isin(HARD["values"]), "")   # Nov 3 (MM US): only the listed values are hard locks; the rest are reported as ignored (run_meta.json)
        out = pd.Series(np.where(out == "", t, np.where(t == "", out, out + ", " + t)), index=frame.index)
    return out
if NEWLOCK:
    _miss = [c for c in HARD["columns"] if c not in df.columns]
    if _miss: raise SystemExit(f"STOP: hard-lock column(s) missing from the DBX file: {_miss}. A run must not carry zero hard locks by accident.")
    if not (_lock_text(df) != "").any(): raise SystemExit(f"STOP: hard-lock column(s) {HARD['columns']} have no values in the DBX file.")
    m["lock_text"] = _lock_text(m)
IGNORED_LOCK_VALUES = {}
if NEWLOCK and HARD.get("values"):
    for _c in HARD["columns"]:
        _r = df[_c].str.strip(); _r = _r[(_r != "") & (_r != "0") & ~_r.isin(HARD["values"])]
        IGNORED_LOCK_VALUES.update(_r.value_counts().to_dict())
    if IGNORED_LOCK_VALUES: print("IGNORED LOCK VALUES (not in hard_lock_rules.values; not hard locks):", IGNORED_LOCK_VALUES)
m["gt"] = (m["lock_text"] != "") if NEWLOCK else ((m[HARD["gt"]["column"]] == HARD["gt"]["equals"]) if "gt" in HARD else False)
if "nonblank_any" in HARD:   # e.g. ENT MX: any non-blank value in the hard-lock column is a hard lock
    for _c in HARD["nonblank_any"]: m["gt"] = m["gt"] | (m[_c].str.strip() != "")
m["fp"] = False if NEWLOCK else np.logical_and.reduce([(m[c] != "") for c in HARD["fp"]["all_nonblank"]]) if "fp" in HARD else False
m["qc"] = (m["billing_state"].str.strip().str.lower() == "quebec") & P["quebec_exception"]

# ---------------- step 2: roll up to hierarchies ----------------
agg = m.groupby("uid").agg(any_gt=("gt", "any"), any_fp=("fp", "any"), any_qc=("qc", "any"),
                           n_accts=("uid", "size"), acv_sum=("acv", "sum")).reset_index()
par = m[m["child/parent"] == "Parent"].merge(agg, on="uid")
h = pd.DataFrame({
    "hierarchy_id": par["uid"].values,
    "book": par["Book: Name"].values,
    "region": par["Book: Name"].map(BOOK_INDEX).fillna("Unmapped").values,
    "is_qc_book": ((par["Book: Name"].str.contains(P["quebec_book_token"]) | par["Book: Name"].isin(P.get("quebec_books", []))) & P["quebec_exception"]).values,   # Nov 17: optional quebec_books list (ENT CA books 4000, 4002 carry no _QC_ token)
    "accounts": par["n_accts"].values,
    "bear": par["bear_hier"].values,
    "acv_parent": par["acv"].values,
    "acv_hier": par["acv_hier_all"].values,
    "customer": (par["uid"].map(_any_cust).fillna(False).values if P["customer_rule"] == "any_account" else (par["acv_hier_all"].values > P["cust_threshold"])),
    "acct_geo": par["FY27 Global Geography Segment"].values,
    "billing_state": par["billing_state"].values,
    "fy28_segment": par["Carving Account Book Segment (Account Id)"].values,
    "country": par["billing_country"].values,
    "has_quebec": par["any_qc"].values,
    "parent_qc": par["qc"].values,
    "gt_flag": par["any_gt"].values,
    "fp_flag": par["any_fp"].values,
})
if VERT: h["vert_raw"] = par["vert_raw"].values
if ACCT:
    _srows = []
    for _u, _g in m[m["uid"].str.endswith("|S")].groupby("uid"):
        _pp = h[h.hierarchy_id == _u[:-2]]
        _pr = _pp.iloc[0].to_dict() if len(_pp) else dict(h.iloc[0].to_dict(), vert_raw=(_g[VERT["source_column"]].str.strip().mode().iloc[0] if VERT else ""), bear=0.0)
        if len(_pp) and VERT: _pr["vert_raw"] = _g[VERT["source_column"]].str.strip().mode().iloc[0]  # Nov 20 Adam: split unit (parent failed) takes the most common vertical of its passing children
        _bk = _g["Book: Name"].mode().iloc[0]
        _pr.update(hierarchy_id=_u, book=_bk, region=BOOK_INDEX.get(_bk, "Unmapped"), is_qc_book=False, acv_parent=0.0, acv_hier=float(_all_acv.get(_u, 0)),
                   customer=(bool(_any_cust.get(_u, False)) if P["customer_rule"] != "aggregated" else float(_all_acv.get(_u, 0)) > P["cust_threshold"]),
                   acct_geo=_g["FY27 Global Geography Segment"].mode().iloc[0], billing_state=_g["billing_state"].iloc[0], fy28_segment=_segv[0], country=P["country"],
                   has_quebec=False, parent_qc=False, gt_flag=bool(_g["gt"].any()), fp_flag=False)
        _srows.append(_pr)
    if _srows: h = pd.concat([h, pd.DataFrame(_srows)], ignore_index=True)
h["split_pin"] = h.hierarchy_id.str.endswith("|S") if ACCT else False
h["geo_aligned"] = (h["acct_geo"] == h["region"])
if VERT:
    h["vertical"] = h.vert_raw.where(h.vert_raw.isin(VERT["values"]), "")
    h["no_vert"] = h.vertical == ""            # left-out hierarchy: no vertical, no cell, never soft-locked (a hard lock is still honored)
    h["book_vert"] = h.book.map(lambda _b: BOOK_CELLS.get(_b, {}).get("vertical", ""))
    h["vert_aligned"] = (~h.no_vert) & (h.vertical == h.book_vert)
    h["cell"] = np.where(h.no_vert | ~h.acct_geo.isin(REGIONS), "", h.vertical + "|" + h.acct_geo)   # the cell this hierarchy belongs to (own vertical x own geography)
else:
    h["no_vert"] = False; h["vert_aligned"] = False; h["cell"] = ""
if ACCT:   # families whose parent passes: BEAR, account count and customer flag come from the passing accounts of the family (any book), not the whole-hierarchy field
    _dpb = pd.to_numeric(_dpu["ASA New BEAR (Account Ext)"], errors="coerce").fillna(0).groupby(_dpu["_unit"]).sum()
    _dpn = _dpu.groupby("_unit").size()
    _mv = _dpb[_dpb.index.str.endswith("|S")]; _mv.index = _mv.index.str[:-2]
    h["bear"] = h["bear"] - np.where(h.hierarchy_id.str.endswith("|S"), 0.0, h.hierarchy_id.map(_mv).fillna(0).values)   # split-off children leave the failing parent's total
    _okp = h["fy28_segment"].isin(_segv) & (h["country"] == P["country"])
    h.loc[_okp, "bear"] = h.loc[_okp, "hierarchy_id"].map(_dpb).fillna(0).values
    h.loc[_okp, "accounts"] = h.loc[_okp, "hierarchy_id"].map(_dpn).fillna(0).astype(int).values
h["bear_total"] = h["bear"]

# ---------------- step 3/4: forced moves, hard locks ----------------
h["seg_fail"] = ~h["fy28_segment"].isin(P["fy28_segment"].split("|"))   # "A|B" = several allowed values
h["cty_fail"] = h["country"] != P["country"]
h["fail"] = h.seg_fail | h.cty_fail
if NEWLOCK:
    # segment and country take precedence over a lock: a lock is honored only if the parent passes both checks
    h["lock_any"] = h.gt_flag
    h["lock_not_honored"] = h.lock_any & h.fail
    h["nh_reason"] = np.select([h.lock_not_honored & h.seg_fail & h.cty_fail, h.lock_not_honored & h.seg_fail, h.lock_not_honored & h.cty_fail],
                               ["parent fails segment and country checks", "parent fails segment check", "parent fails country check"], "")
    h["hard_gt"] = h.lock_any & ~h.fail      # column name kept for the workbook and page; = honored hard locks
    h["hard_fp"] = False
    h["hard"] = h.hard_gt
    h["forced_segment"] = h.seg_fail & ~h.hard
    h["forced_geography"] = h.cty_fail & ~h.hard & ~h.seg_fail
    h["forced_sc"] = h.fail & ~h.hard
    def _fam(g):   # family hierarchy lock reason: parent's text, else the locked children's texts joined (deduped)
        p = g.loc[g["child/parent"] == "Parent", "lock_text"]
        if len(p) and p.iloc[0]: return p.iloc[0]
        seen = []
        for t in g.sort_values("Account: ID")["lock_text"]:
            if t and t not in seen: seen.append(t)
        return " | ".join(seen)
    h["family_lock_reason"] = h.hierarchy_id.map(m.groupby("uid").apply(_fam, include_groups=False)).fillna("")
else:
    h["hard_gt"] = h.gt_flag
    h["hard_fp"] = h.fp_flag & ~h.fail & ~h.gt_flag   # FP does not win over seg/country
    h["hard"] = h.hard_gt | h.hard_fp
    h["forced_segment"] = h.seg_fail & ~h.gt_flag
    h["forced_geography"] = h.cty_fail & ~h.gt_flag & ~h.seg_fail
    h["forced_sc"] = h.fail & ~h.gt_flag
h["forced_quebec"] = h.has_quebec & ~h.hard & ~h.is_qc_book & ~h.forced_sc
h["forced"] = h.forced_sc | h.forced_quebec
# balance membership: follows the parent. Quebec-parent hierarchies count only if hard-locked in a non-QC book.
if P["balance_excludes_quebec_parent"]:
    h["in_balance"] = (~h.parent_qc) | (h.hard & ~h.is_qc_book)
else:
    h["in_balance"] = True
h["bear"] = np.where(h.in_balance, h.bear_total, 0.0)
h["cust_bal"] = h.customer & h.in_balance
h["gt_stays_despite_fail"] = (h.gt_flag & h.fail) if not NEWLOCK else False

# ---------------- step 5: size each book ----------------
books = sorted(set(h.book) | set(BOOK_INDEX))
rows = []
for b in books:
    s = h[h.book == b]
    N = len(s)
    req = math.ceil(P["retained_target"] * N - 1e-9)
    H = int(s.hard.sum())
    need = max(0, req - H)
    rows.append(dict(book=b, N=N, req=req, H=H, soft_needed=need))
sz = pd.DataFrame(rows).set_index("book")

# region averages (target BEAR per book): in-scope BEAR (not forced out of segment/country) / books in region
inscope = h[~h.forced_sc]
_G = "cell" if VERT else "region"      # balance group of a hierarchy
if VERT: inscope = inscope[inscope.cell != ""]   # left-out hierarchies (and hierarchies with no valid region) are in no cell
# incoming accounts (outside this segment's books)
inc = pd.DataFrame()
if P["include_incoming_in_target"]:
    x = df[(df["Carving Account Book Segment (Account Id)"].isin(P["fy28_segment"].split("|"))) & (df["billing_country"] == P["country"])
           & (~df["Book: Name"].str.contains(P["book_filter"]))].copy()
    x["bear"] = pd.to_numeric(x["ASA New BEAR (Account Ext)"], errors="coerce").fillna(0)
    x["acv"] = pd.to_numeric(x["active_acv_usd"], errors="coerce").fillna(0)
    x["acv_hier_all"] = x["Account: Ult Parent ID"].map(_all_acv).fillna(0)
    x["cust_any"] = x["Account: Ult Parent ID"].map(_any_cust).fillna(False)
    x["region"] = x["FY27 Global Geography Segment"]
    if VERT:
        _pv = df[df["child/parent"] == "Parent"].drop_duplicates("Account: Ult Parent ID").set_index("Account: Ult Parent ID")[VERT["source_column"]].str.strip()
        x["vertical"] = x["Account: Ult Parent ID"].map(_pv).fillna("")
        x["own_vert"] = x[VERT["source_column"]].str.strip()   # Nov 12: the incoming account's own vertical (accounts basis)
        x = x[x.vertical.isin(VERT["values"])]
        x["cell"] = x.vertical + "|" + x.region
    x["qc"] = (x["billing_state"].str.strip().str.lower() == "quebec") & P["quebec_exception"]
    if ACCT: x["Account: Ult Parent ID"] = x["_unit"]   # passing children of a failing parent with no booked member arrive as their own incoming unit
    x = x[(~x["Account: Ult Parent ID"].isin(set(h.hierarchy_id))) & (~x.qc) & (x.region.isin(REGIONS))]
    inc = x
    print("INCOMING", len(inc), inc.groupby(_G).bear.sum().round(0).to_dict())
SPLIT = pd.DataFrame()
def _build_split():
    _src = {u: "In-segment family" for u in h.loc[~(h.seg_fail | h.cty_fail), "hierarchy_id"]}
    if len(inc): _src.update({u: "Incoming family" for u in inc["Account: Ult Parent ID"].unique()})
    f = df.drop_duplicates("Account: ID")
    f = f[f["Account: Ult Parent ID"].isin(_src) & ~f["_pass"]].copy()
    _sf = ~f["Carving Account Book Segment (Account Id)"].isin(_segv); _cf = f["billing_country"] != P["country"]
    f["reason"] = np.select([_sf & _cf, _sf, _cf], ["FY28 segment and billing country", "FY28 segment", "Billing country"], "")
    f["in_books_today"] = np.where(f["Book: Name"].str.contains(P["book_filter"]) & ~f["Book: Name"].isin(SEG.get("exclude_books", [])), "Yes", "No")
    _g = df.drop_duplicates("Account: ID"); _g = _g[_g["_unit"].str.endswith("|S")].copy()
    _pf = df[(df["child/parent"] == "Parent")].drop_duplicates("Account: Ult Parent ID").set_index("Account: Ult Parent ID")
    _pt = _pf["Carving Account Book Segment (Account Id)"].isin(_segv); _pc = _pf["billing_country"] == P["country"]
    _prs = pd.Series(np.select([~_pt & ~_pc, ~_pt, ~_pc], ["Parent fails FY28 segment and billing country", "Parent fails FY28 segment", "Parent fails billing country"], ""), index=_pf.index)
    _gd = pd.DataFrame({"hierarchy_id": _g["_unit"], "account_id": _g["Account: ID"], "role": _g["child/parent"], "family_source": np.where(_g["Account: Ult Parent ID"].isin(_pf.index), "Split from failing parent", "No parent in the export"),
        "failed_test": _g["Account: Ult Parent ID"].map(_prs).fillna("Parent not in the export"), "fy28_segment": _g["Carving Account Book Segment (Account Id)"], "billing_country": _g["billing_country"],
        "in_books_today": np.where(_g["Book: Name"].str.contains(P["book_filter"]) & ~_g["Book: Name"].isin(SEG.get("exclude_books", [])), "Yes", "No"),
        "current_book": _g["Book: Name"], "account_bear": pd.to_numeric(_g["ASA New BEAR (Account Ext)"], errors="coerce").fillna(0).values})
    _fd = pd.DataFrame({"hierarchy_id": f["Account: Ult Parent ID"], "account_id": f["Account: ID"], "role": f["child/parent"], "family_source": f["Account: Ult Parent ID"].map(_src),
        "failed_test": f["reason"], "fy28_segment": f["Carving Account Book Segment (Account Id)"], "billing_country": f["billing_country"], "in_books_today": f["in_books_today"],
        "current_book": f["Book: Name"], "account_bear": pd.to_numeric(f["ASA New BEAR (Account Ext)"], errors="coerce").fillna(0).values})
    return pd.concat([_fd, _gd]).sort_values(["hierarchy_id", "role", "account_id"])
reg_bear = inscope.groupby(_G).bear.sum()
if len(inc): reg_bear = reg_bear.add(inc.groupby(_G).bear.sum(), fill_value=0)
reg_books_all = pd.Series({b: KEY(b) for b in BOOK_INDEX}).value_counts()
reg_books_existing = pd.Series({b: KEY(b) for b in BOOK_INDEX if b in set(h.book)}).value_counts()
reg_books = reg_books_all if P["include_new_books_in_target"] else reg_books_existing
reg_target = (reg_bear / reg_books).to_dict()
reg_target_alt = (reg_bear / (reg_books_existing if P["include_new_books_in_target"] else reg_books_all)).to_dict()
# customers target per region, same approach
reg_cust = inscope[inscope.cust_bal].groupby(_G).size()
if len(inc): reg_cust = reg_cust.add((inc[inc.cust_any] if P["customer_rule"] == "any_account" else inc[inc.acv_hier_all > P["cust_threshold"]]).groupby(_G).size(), fill_value=0)
reg_cust_target = (reg_cust / reg_books).to_dict()

# ---------------- step 6 (outlier 5): release marking for over-band books ----------------
h["release"] = False
h["release_reason"] = ""
rel_info = {}
for b in books:
    s = h[h.book == b]
    if s.empty: continue
    tgt = reg_target.get(KEY(b), np.nan)
    if np.isnan(tgt): continue
    hi = tgt * (1 + P["bear_band"])
    base = s[~s.forced].bear.sum()  # BEAR left after forced moves
    shed = base - hi
    if shed > 0:
        cand = s[(~s.hard) & (~s.forced) & (~s.no_vert) & (~s.split_pin) & (s.bear > 0)].sort_values("bear", ascending=False)   # split units (passing children of a failing parent) are never released
        # never release so many that the 60% retained requirement can no longer be met
        max_rel = max(0, len(cand) - int(sz.loc[b, "soft_needed"]))
        cum, ids = 0.0, []
        for idx, r in cand.iterrows():
            if cum >= shed or len(ids) >= max_rel: break
            ids.append(idx); cum += r.bear
        h.loc[ids, "release"] = True
        h.loc[ids, "release_reason"] = "over BEAR band: release largest non-locked"
        rel_info[b] = (shed, len(ids), cum, max_rel)
    else:
        rel_info[b] = (0.0, 0, 0.0, 0)

# ---------------- step 7/8: stratified soft-lock fill ----------------
h["soft"] = False
h["soft_rank"] = np.nan
h["soft_stratum"] = ""
h["soft_source"] = ""
fill_info = {}

def stratified_pick(cand, k, cust_target, region):
    """Pick k rows evenly spaced across BEAR rank; inside each window prefer the row that keeps
    the retained customer share near cust_target, then geo-aligned, then closest to window centre."""
    n = len(cand)
    if k <= 0 or n == 0: return []
    if k >= n: return list(cand.index)
    cand = cand.sort_values("bear").reset_index()
    edges = np.linspace(0, n, k + 1)
    chosen, ncust = [], 0
    for i in range(k):
        lo, hi = int(round(edges[i])), max(int(round(edges[i + 1])), int(round(edges[i])) + 1)
        win = cand.iloc[lo:hi]
        centre = (lo + hi - 1) / 2.0
        want_cust = (ncust / max(len(chosen), 1)) < cust_target if chosen else cust_target >= 0.5
        best, bsc = None, None
        for pos, r in win.iterrows():
            if VERT:   # MM US order (Nov 3): customer share, then geo and vertical aligned, then geo aligned, then vertical aligned, then window centre
                sc = (0 if r.customer == want_cust else 1, 0 if (r.geo_aligned and r.vert_aligned) else 1, 0 if r.geo_aligned else 1, 0 if r.vert_aligned else 1, abs(pos - centre))
            else:
                sc = (0 if r.customer == want_cust else 1, 0 if r.geo_aligned else 1, abs(pos - centre))
            if bsc is None or sc < bsc: best, bsc = r, sc
        chosen.append(best["index"]); ncust += int(best.customer)
    return chosen

for b in books:
    s = h[h.book == b]
    if s.empty:
        fill_info[b] = dict(pool_non_qc=0, pool_qc=0, placed=0, placed_non_qc=0, placed_qc=0, n_step=np.nan); continue
    need = int(sz.loc[b, "soft_needed"])
    _pins = s[s.split_pin & (~s.hard) & (~s.forced)]   # Nov 11: a split unit booked here stays here as its own unit; it counts toward the retained floor and is not part of the ranking pool
    for _i in _pins.index: h.loc[_i, ["soft", "soft_source"]] = [True, "Split unit retained (parent fails)"]
    need = max(0, need - len(_pins))
    pool = s[(~s.hard) & (~s.forced) & (~s.release) & (~s.no_vert) & (~s.split_pin)]
    non_q = pool[~pool.has_quebec]
    q = pool[pool.has_quebec] if (bool(s.is_qc_book.iloc[0]) and P["quebec_soft_lock_in_qc_books"]) else pool.iloc[0:0]
    share = s[~s.forced & s.in_balance].customer.mean() if (~s.forced & s.in_balance).any() else 0.5
    take_nq = min(need, len(non_q))
    pick_nq = stratified_pick(non_q, take_nq, share, None)
    pick_q = stratified_pick(q, min(need - take_nq, len(q)), share, None)
    for idx in pick_nq:
        h.loc[idx, ["soft", "soft_source"]] = [True, "non-Quebec stratified"]
    for idx in pick_q:
        h.loc[idx, ["soft", "soft_source"]] = [True, "Quebec account in Quebec book"]
    placed = len(pick_nq) + len(pick_q)
    fill_info[b] = dict(pool_non_qc=len(non_q), pool_qc=len(q), placed=placed,
                        placed_non_qc=len(pick_nq), placed_qc=len(pick_q),
                        n_step=(len(non_q) / take_nq if take_nq else np.nan))

# rank within book by BEAR for soft locks and stratum tag (low/mid/high third of the book's pool BEAR)
for b in books:
    s = h[(h.book == b)]
    if s.empty: continue
    pool_all = s[(~s.hard) & (~s.forced)].bear
    if pool_all.empty: continue
    q1, q2 = pool_all.quantile([1/3, 2/3])
    h.loc[s.index, "bear_tier"] = np.where(s.bear <= q1, "Low", np.where(s.bear <= q2, "Mid", "High"))
h["bear_tier"] = h["bear_tier"].fillna("")

# final status and reason code
def status(r):
    if r.hard_gt: return "Hard lock" if NEWLOCK else "Hard lock: GT"
    if r.hard_fp: return "Hard lock: FP"
    if r.forced_segment: return "Forced move: FY28 segment"
    if r.forced_geography: return "Forced move: FY28 country"
    if r.forced_quebec: return "Forced move: Quebec placement"
    if r.soft: return "Soft lock"
    if r.release: return "Released (over BEAR band)"
    return "Unlocked (Fullcast decides)"
h["final_status"] = h.apply(status, axis=1)
h["locked"] = h.hard | h.soft
reason = {
    "Hard lock: GT": "GT: FY28 Lock (wins over segment/country)",
    "Hard lock": "",
    "Hard lock: FP": "FP: first purchase after 05/01/2026 and AO=FPO",
    "Soft lock": "Soft lock: stratified rank by BEAR",
}
h["reason_code"] = h.final_status.map(reason).fillna("")
h.loc[h.final_status.str.startswith("Forced"), "reason_code"] = h.final_status
if NEWLOCK: h.loc[h.final_status == "Hard lock", "reason_code"] = h.family_lock_reason
h["final_book_if_locked"] = np.where(h.locked, h.book, "")

# ---------------- book summary ----------------
S = []
for b in books:
    s = h[h.book == b]
    N = len(s)
    reg = BOOK_INDEX.get(b, "Unmapped")
    tgt = reg_target.get(KEY(b), np.nan)
    ctgt = reg_cust_target.get(KEY(b), np.nan)
    lo, hi = tgt * (1 - P["bear_band"]), tgt * (1 + P["bear_band"])
    new = N == 0
    f = fill_info[b]
    ret = s[s.locked]
    r = dict(
        book=b, region=reg, new_book=("Yes" if new else ""),
        fy27_hierarchies=N, fy27_accounts=int(s.accounts.sum()),
        forced_segment=int(s.forced_segment.sum()), forced_geography=int(s.forced_geography.sum()),
        forced_quebec=int(s.forced_quebec.sum()), forced_total=int(s.forced.sum()),
        forced_pct=(s.forced.sum() / N if N else 0),
        hard_gt=int(s.hard_gt.sum()), hard_fp=int(s.hard_fp.sum()), hard_total=int(s.hard.sum()),
        fy27_bear=s.bear.sum(), fy27_bear_total=s.bear_total.sum(), quebec_parent_excluded=int((~s.in_balance).sum()), bear_after_forced=s[~s.forced].bear.sum(),
        region_target_bear=tgt, region_target_bear_alt=reg_target_alt.get(KEY(b), np.nan), band_low=lo, band_high=hi,
        pool_before_release=int(((~s.hard) & (~s.forced)).sum()),
        bear_after_forced_vs_target=((s[~s.forced].bear.sum() / tgt - 1) if tgt else np.nan),
        fy27_customers=int(s.customer.sum()), customers_after_forced=int(s[~s.forced].cust_bal.sum()),
        retained_required=int(sz.loc[b, "req"]), soft_needed=int(sz.loc[b, "soft_needed"]),
        eligible_pool_non_qc=f["pool_non_qc"], eligible_pool_qc=f["pool_qc"],
        soft_placed=f["placed"], soft_placed_non_qc=f["placed_non_qc"], soft_placed_qc=f["placed_qc"],
        every_nth=(round(f["n_step"], 2) if f["n_step"] == f["n_step"] else ""),
        soft_low=int(((s.soft) & (s.bear_tier == "Low")).sum()),
        soft_mid=int(((s.soft) & (s.bear_tier == "Mid")).sum()),
        soft_high=int(((s.soft) & (s.bear_tier == "High")).sum()),
        soft_customers=int((s.soft & s.customer).sum()), soft_prospects=int((s.soft & ~s.customer).sum()),
        soft_geo_aligned=int((s.soft & s.geo_aligned).sum()), soft_geo_not=int((s.soft & ~s.geo_aligned).sum()),
        released=int(s.release.sum()),
        retained_hier=len(ret), retained_pct=(len(ret) / N if N else np.nan),
        max_disruption_pct=((N - len(ret)) / N if N else np.nan),
        retained_bear=ret.bear.sum(), retained_bear_vs_target=(ret.bear.sum() / tgt - 1 if tgt else np.nan),
        bear_gap_for_fullcast=(tgt - ret.bear.sum()), unlocked_bear_available=s[~s.locked & ~s.forced].bear.sum(),
        retained_customers=int(ret.cust_bal.sum()), retained_geo_aligned_pct=(ret.geo_aligned.mean() if len(ret) else np.nan),
        free_room=(P["disruption_cap"] * N - s.forced.sum()),
        free_room_pct=((P["disruption_cap"] * N - s.forced.sum()) / N if N else np.nan),
        pool_vs_need=(((f["pool_non_qc"] + f["pool_qc"]) / int(sz.loc[b, "soft_needed"])) if int(sz.loc[b, "soft_needed"]) else np.nan),
        cust_target=ctgt,
    )
    if VERT: r.update(book_vertical=BOOK_CELLS.get(b, {}).get("vertical", ""), cell=KEY(b), soft_vert_aligned=int((s.soft & s.vert_aligned).sum()),
                      left_out_hierarchies=int(s.no_vert.sum()), left_out_hard_locked=int((s.no_vert & s.hard).sum()))
    S.append(r)
bs = pd.DataFrame(S)
avg_ret_cust = bs[bs.fy27_hierarchies > 0].retained_customers.mean()
bs["retained_cust_vs_avg"] = np.where(bs.fy27_hierarchies > 0, bs.retained_customers / avg_ret_cust - 1, np.nan)

# ---------------- data flags per book ----------------
acc = m.copy()
parent_book = h.set_index("hierarchy_id")["book"].to_dict()
acc["parent_book"] = acc["uid"].map(parent_book)
acc["is_orphan"] = acc["parent_book"].isna()
acc["child_other_book"] = (~acc.is_orphan) & (acc["child/parent"] == "Child") & (acc["Book: Name"] != acc["parent_book"])
_stc = [c for c in acc.columns if c.strip() in ("Account Book Status - NEW", "Account Book Status")]   # DBX_30Oct renamed the column (dropped " - NEW", trailing space)
if len(_stc) != 1: raise SystemExit(f"STOP: expected one Account Book Status column, found {_stc}")
acc["overcarve"] = acc[_stc[0]].str.startswith("Secondary")
hier_flags = acc.groupby("uid").agg(child_flag_only=("gt", "any")).reset_index()
bs["data_children_other_book"] = bs.book.map(acc[acc.child_other_book].groupby("Book: Name").size()).fillna(0).astype(int)
bs["data_overcarve_rows"] = bs.book.map(acc[acc.overcarve].groupby("Book: Name").size()).fillna(0).astype(int)
bs["data_orphan_children"] = bs.book.map(acc[acc.is_orphan].groupby("Book: Name").size()).fillna(0).astype(int)
parent_flag = m[m["child/parent"] == "Parent"].set_index("uid")
child_hl = m[(m["child/parent"] == "Child") & (m["gt"] | m["fp"])].groupby("uid").size()
pf = parent_flag.reindex(child_hl.index)
mask = ~(pf["gt"] | pf["fp"]).fillna(False)
child_only = pf[mask].groupby("Book: Name").size()
bs["data_child_hardlock_without_parent"] = bs.book.map(child_only).fillna(0).astype(int)

if NEWLOCK:
    acc["seg_fail_a"] = ~acc["Carving Account Book Segment (Account Id)"].isin(P["fy28_segment"].split("|"))
    acc["cty_fail_a"] = acc["billing_country"] != P["country"]
    _hon = h.set_index("hierarchy_id")["hard_gt"]
    acc["hier_honored"] = acc["uid"].map(_hon).fillna(False).astype(bool)
    _cf = acc[(acc.lock_text != "") & acc.hier_honored & (acc.seg_fail_a | acc.cty_fail_a)]
    bs["data_locked_children_failing"] = bs.book.map(_cf.groupby("parent_book").size()).fillna(0).astype(int)
else:
    bs["data_locked_children_failing"] = 0
# ---------------- flags ----------------
def flags(r):
    out = {}
    N = r.fy27_hierarchies
    if r.new_book == "Yes":
        out["new_book_allocations"] = "Empty book: filled only by moves out of other books; expected to land under the BEAR band"
    big = h[(h.book == r.book) & h.hard_gt & (h.bear > P["big_hier_pct"] * max(r.fy27_bear, 1))]
    if len(big):
        out["gt_account_size"] = f"{len(big)} {'locked' if NEWLOCK else 'GT'} hierarchy over {int(P['big_hier_pct']*100)}% of book BEAR ({big.bear.max():,.0f}); disruption wins, band may be unreachable"
    risks = []
    if N:
        if r.forced_pct > P["forced_pct_flag"]: risks.append(f"forced {r.forced_pct:.0%}")
        if r.free_room_pct < P["free_room_flag"]: risks.append(f"free room {r.free_room_pct:.0%} of N")
        if r.pool_vs_need == r.pool_vs_need and r.pool_vs_need < P["pool_ratio_flag"]: risks.append(f"pool {r.pool_vs_need:.2f}x need")
        if r.soft_placed < r.soft_needed: risks.append(f"soft locks short by {r.soft_needed - r.soft_placed}")
        if r.max_disruption_pct > P["disruption_cap"] + 1e-9: risks.append(f"max disruption {r.max_disruption_pct:.0%} above cap")
    if risks: out["disruption_limit_risk"] = "; ".join(risks)
    be = []
    if N and r.region_target_bear == r.region_target_bear:
        if r.retained_bear > r.band_high: be.append("retained BEAR above band top (Fullcast cannot fix by adding)")
        for edge, nm in [(r.band_low, "band bottom"), (r.band_high, "band top")]:
            if edge and abs(r.retained_bear - edge) / edge < P["edge_pct"]: be.append(f"retained BEAR within 1% of {nm}")
        ri = rel_info.get(r.book)
        if ri and ri[0] > 0:
            be.append(f"over band by {ri[0]:,.0f} BEAR after forced moves; released {ri[1]} largest (limit {ri[3]}), covered {ri[2]:,.0f}" + ("" if ri[2] >= ri[0] else " - not fully reachable"))
    if N and r.retained_cust_vs_avg == r.retained_cust_vs_avg and abs(r.retained_cust_vs_avg) > P["cust_dev_flag"]:
        be.append(f"retained customers {r.retained_cust_vs_avg:+.0%} vs avg")
    if be: out["bear_customer_edge"] = "; ".join(be)
    dflags = []
    if r.data_children_other_book: dflags.append(f"{r.data_children_other_book} children in a different book than parent")
    if r.data_overcarve_rows: dflags.append(f"{r.data_overcarve_rows} Secondary: Overcarve rows")
    if r.data_orphan_children: dflags.append(f"{r.data_orphan_children} children with parent outside {SEG.get('segment_label') or P.get('segment_name')} books")
    if r.data_child_hardlock_without_parent: dflags.append(f"{r.data_child_hardlock_without_parent} hierarchies locked by a child flag only")
    sb = h[h.book == r.book]
    n_mixed = int((sb.has_quebec & ~sb.parent_qc).sum())
    if n_mixed: dflags.append(f"{n_mixed} hierarchies with a Quebec child but non-Quebec parent counted in full (follow the parent)")
    if VERT:
        _lo, _loh = int(sb.no_vert.sum()), int((sb.no_vert & sb.hard).sum())
        if _lo: dflags.append(f"{_lo} hierarchies with no vertical (column M not Transportation, Construction or Field Services): excluded from soft lock (parking lot, needs review)")
        if _loh: dflags.append(f"{_loh} of them hard-locked (no vertical): lock honored")
    if r.quebec_parent_excluded: dflags.append(f"{r.quebec_parent_excluded} Quebec-parent hierarchies excluded from balance")
    if NEWLOCK:
        n_nh = int(sb.lock_not_honored.sum())
        if n_nh: dflags.append(f"{n_nh} hierarchies with a lock not honored (parent fails segment or country; goes through the normal carve)")
        if r.data_locked_children_failing: dflags.append(f"{r.data_locked_children_failing} locked children fail segment or country but stay with their locked family")
    if r.book not in BOOK_INDEX: dflags.append("book not in Book Index")
    if dflags: out["data_flags"] = "; ".join(dflags)
    return pd.Series(out)
fl = bs.apply(flags, axis=1)
for c in ["new_book_allocations", "gt_account_size", "disruption_limit_risk", "bear_customer_edge", "data_flags"]:
    bs["flag_" + c] = fl[c].fillna("") if c in fl else ""
bs["flag_count"] = (bs[[c for c in bs.columns if c.startswith("flag_") and c != "flag_count"]] != "").sum(axis=1)

# ---------------- account makeup ----------------
hh = h.set_index("hierarchy_id")
acc["hier_status"] = acc["uid"].map(hh["final_status"])
acc["hier_reason"] = acc["uid"].map(hh["reason_code"])
acc["locked"] = acc["uid"].map(hh["locked"]).fillna(False)
acc["book_after_locks"] = np.where(acc.locked, acc["parent_book"], "")
if NEWLOCK:
    acc["family_lock_reason"] = np.where(acc.locked.astype(bool), acc["hier_reason"], "")   # family lock reason: why the whole family (ultimate parent) is locked; hard = lock column text, soft = soft-lock rule
    _nhr = acc.uid.map(hh["nh_reason"]).fillna("")
    _cfail = np.where(acc.seg_fail_a & acc.cty_fail_a, "segment and country", np.where(acc.seg_fail_a, "segment", np.where(acc.cty_fail_a, "country", "")))
    acc["lock_honored"] = np.where(acc.lock_text == "", "",
                           np.where(_nhr != "", "No: " + _nhr,
                           np.where(_cfail != "", (("No: the account fails the " + pd.Series(_cfail, index=acc.index) + " check (excluded and flagged in Split hierarchies)") if ACCT else ("Yes, but the account fails the " + pd.Series(_cfail, index=acc.index) + " check (stays with its locked family)")), "Yes")))
def acc_stage(r):
    if r.is_orphan: return f"Not in scope: parent outside {SEG.get('segment_label') or P.get('segment_name')} books"
    st = r.hier_status
    if r.locked:
        return "Stays (locked)" if r["Book: Name"] == r.parent_book else "Joins parent's book (locked)"
    if st.startswith("Forced"): return "Leaves (forced)"
    return "Unlocked (Fullcast decides)"
acc["after_stage"] = acc.apply(acc_stage, axis=1)
acc_out = acc[["Account: ID", "uid", "child/parent", "Book: Name", "billing_state", "billing_country",
               "Carving Account Book Segment (Account Id)", "bear_acct", "bear_hier", "acv", "hier_status", "hier_reason",
               "book_after_locks", "after_stage"]].rename(columns={
    "Account: ID": "account_id", "uid": "hierarchy_id", "child/parent": "role", "Book: Name": "fy27_book",
    "Carving Account Book Segment (Account Id)": "fy28_segment", "bear_acct": "account_bear",
    "bear_hier": "hierarchy_bear", "acv": "active_acv_usd", "hier_status": "hierarchy_outcome",
    "hier_reason": "reason_code", "book_after_locks": "book_after_locks", "after_stage": "account_outcome"})
_cust_h = h.set_index("hierarchy_id").customer
if NEWLOCK:
    acc_out["account_lock_reason"] = acc["lock_text"].values
    acc_out["family_lock_reason"] = acc["family_lock_reason"].values
    acc_out["lock_honored"] = acc["lock_honored"].values
acc_out["customer"] = np.where(acc_out.hierarchy_id.map(_cust_h).fillna(False), "Customer", "Prospect")

# ---------------- hierarchy trace ----------------
tr = h.copy()
tr["step3_forced"] = np.select([tr.forced_segment, tr.forced_geography, tr.forced_quebec],
                               ["Yes: FY28 segment", "Yes: FY28 country", "Yes: Quebec placement"], "No")
tr["step4_hard_lock"] = np.select([tr.hard_gt, tr.hard_fp], ["Hard lock" if NEWLOCK else "GT", "FP"], "No")
if NEWLOCK:
    tr["lock_not_honored"] = np.where(tr.lock_not_honored, "Yes: " + tr.nh_reason, "")
    tr["family_lock_reason"] = np.where(tr.locked, tr.reason_code, "")
tr["no_vertical"] = np.where(tr.no_vert, "Yes", ""); tr["vert_aligned_txt"] = np.where(tr.vert_aligned, "Yes", "No")
tr["gt_overrides_segment_country"] = np.where(tr.gt_stays_despite_fail, "Yes", "")
tr["step5_release"] = np.where(tr.release, "Released", "")
tr["step7_soft_lock"] = np.where(tr.soft, "Soft lock", "")
tr["soft_source"] = tr["soft_source"]
tr["in_balance_txt"] = np.where(tr.in_balance, "Yes", "No: Quebec parent")
trace = tr[["hierarchy_id", "book", "region", "accounts", "bear", "bear_total", "in_balance_txt", "customer", "acct_geo", "geo_aligned", "has_quebec",
            "bear_tier", "fy28_segment", "country", "step3_forced", "step4_hard_lock", "gt_overrides_segment_country",
            "step5_release", "step7_soft_lock", "soft_source", "final_status", "reason_code", "final_book_if_locked"] + (["family_lock_reason", "lock_not_honored"] if NEWLOCK else []) + (["vertical", "vert_raw", "cell", "vert_aligned_txt", "no_vertical"] if VERT else [])].copy()
trace["customer"] = np.where(trace.customer, "Customer", "Prospect")
trace = trace.rename(columns={"in_balance_txt": "in_balance"})
trace["geo_aligned"] = np.where(trace.geo_aligned, "Yes", "No")
trace["has_quebec"] = np.where(trace.has_quebec, "Yes", "")
trace = trace.rename(columns={"book": "fy27_book", "final_status": "final_outcome"}).sort_values(["fy27_book", "bear"], ascending=[True, False])

# ---------------- lock upload ----------------
lk = acc[acc.locked & (acc["_pass"] if ACCT else True)].copy()
lk["lock_type"] = lk["hier_status"].map({"Hard lock: GT": "Hard", "Hard lock: FP": "Hard", "Hard lock": "Hard", "Soft lock": "Soft"})
lk["ultimate_parent_id"] = lk["Account: Ult Parent ID"]
lk["is_ultimate_parent"] = np.where(lk["Account: ID"] == lk["Account: Ult Parent ID"], "Yes", "No")
_mx = h.set_index("hierarchy_id")
_mixed = set(_mx.index[_mx.has_quebec & ~_mx.parent_qc])
lk["mixed_hierarchy"] = np.where(lk["Account: Ult Parent ID"].isin(_mixed), "Yes", "")
lock_upload = lk[["Account: ID", "parent_book", "lock_type", "hier_reason", "ultimate_parent_id", "is_ultimate_parent", "mixed_hierarchy"]].rename(columns={
    "Account: ID": "account_id", "parent_book": "book_node", "hier_reason": "reason"}).sort_values(["book_node", "lock_type"])
if NEWLOCK:   # the old single reason column is replaced by two: account lock reason (own DBX text) and family lock reason (ultimate-parent level)
    lock_upload = lock_upload.rename(columns={"reason": "family_lock_reason"})
    lock_upload.insert(3, "account_lock_reason", lk.loc[lock_upload.index, "lock_text"])
    lock_upload["lock_honored"] = lk.loc[lock_upload.index, "lock_honored"]
mixed_list = _mx.loc[sorted(_mixed)].reset_index()[["hierarchy_id", "book", "accounts", "bear_total"]] if _mixed else pd.DataFrame(columns=["hierarchy_id","book","accounts","bear_total"])

# ---------------- checks ----------------
checks = []
if BASE:
    b0 = pd.read_csv(BASE).set_index("book")
    c = bs.set_index("book")
    for col_b, col_n in [("N", "fy27_hierarchies"), ("forced", "forced_total"), ("hard", "hard_total"), ("req", "retained_required"), ("soft_needed", "soft_needed")]:
        d = (c.loc[b0.index, col_n] - b0[col_b]).abs().max()
        checks.append((col_n, "max abs diff vs baseline", float(d)))
    d = (c.loc[b0.index, "bear_after_forced"] - b0["BEAR_after_forced"]).abs().max()
    checks.append(("bear_after_forced", "max abs diff vs baseline", float(d)))
    d = (c.loc[b0.index, "fy27_customers"] - b0["cust"]).abs().max()
    checks.append(("fy27_customers", "max abs diff vs baseline", float(d)))
    d = (c.loc[b0.index, "pool_before_release"] - b0["pool_withQC"]).abs().max()
    checks.append(("pool_before_release", "max abs diff vs baseline", float(d)))
# invariants
inv = []
inv.append(("hierarchies total", int(len(h))))
inv.append(("no hierarchy both forced and hard", int((h.forced & h.hard).sum())))
inv.append(("soft locks only on eligible", int((h.soft & (h.hard | h.forced | h.release)).sum())))
inv.append(("Quebec hierarchies soft-locked in non-QC books", int((h.soft & h.has_quebec & ~h.is_qc_book).sum())))
inv.append((f"books under {P['retained_target']:.0%} retained (excl. new)", int(((bs.fy27_hierarchies > 0) & (bs.retained_hier < bs.retained_required)).sum())))
inv.append((f"books with max disruption above {P['disruption_cap']:.0%}", int(((bs.fy27_hierarchies > 0) & (bs.max_disruption_pct > P["disruption_cap"] + 1e-9)).sum())))

if VERT: inv.append(("left-out (no vertical) hierarchies soft-locked (must be 0)", int((h.soft & h.no_vert).sum())))
if NEWLOCK: inv.append(("honored locks on a parent that fails segment/country (must be 0)", int((h.hard & h.fail).sum())))
# ---------------- lock review (new lock rules): everything a reviewer must see about locks ----------------
LR = []
if NEWLOCK:
    _lk_all = _lock_text(df); _in_seg = df["Book: Name"].str.contains(P["book_filter"])
    def _lr(frame_rows, finding, detail):
        for _, r in frame_rows.iterrows():
            LR.append(dict(account_id=r["Account: ID"], hierarchy_id=r["Account: Ult Parent ID"], role=r["child/parent"], current_book=r["Book: Name"],
                           billing_country=r["billing_country"], fy28_segment=r["Carving Account Book Segment (Account Id)"], lock_text=r["_lk"], finding=finding,
                           detail=detail if isinstance(detail, str) else detail(r)))
    _d = df.assign(_lk=_lk_all)
    _hh = h.set_index("hierarchy_id")
    _lra = _d[_in_seg & (_d._lk != "") & _d["Account: Ult Parent ID"].isin(_hh.index[_hh.lock_not_honored])]
    _lr(_lra, "Lock not honored", lambda r: _hh.loc[r["Account: Ult Parent ID"], "nh_reason"] + "; whole hierarchy goes through the normal carve")
    _c = _d[_in_seg & (_d._lk != "") & _d["Account: Ult Parent ID"].isin(_hh.index[_hh.hard]) &
            (~_d["Carving Account Book Segment (Account Id)"].isin(P["fy28_segment"].split("|")) | (_d["billing_country"] != P["country"]))]
    _lr(_c, ("Locked account fails segment or country (excluded from the family lock)" if ACCT else "Locked account fails segment or country (hierarchy lock honored)"), ("excluded: not locked, not counted, flagged in Split hierarchies" if ACCT else "stays with its locked family in the parent's book"))
    _o = _d[(~_in_seg) & (_d._lk != "")]
    _lr(_o, "Data gap: lock on an account in a book outside this segment's books", "not honored and kept out of the lock file; current book shown")
    _orph = acc[acc.is_orphan & (acc.lock_text != "")]
    _lr(_d[_d["Account: ID"].isin(_orph["Account: ID"])], "Data gap: locked account whose parent is outside this segment's books", "hierarchy not placed; left for Fullcast")
    for c in SEG.get("other_lock_columns", []):
        t = _d[c].str.strip(); _x = _d[(_d._lk != "") & (t != "") & (t != "0")]
        _lr(_x, f"Conflict: also locked in {c}", "resolve by hand; this run does not decide between segments")
    if VERT:
        _lo = _d[_in_seg & (_d._lk != "") & _d["Account: Ult Parent ID"].isin(_hh.index[_hh.hard & _hh.no_vert])]
        _lr(_lo, "Hard locked, no vertical (left-out hierarchy)", "lock honored; the hierarchy has no vertical so it is never soft-locked (parking lot, needs review)")
    _mb = acc[acc.hier_honored & acc.child_other_book & (acc["_pass"] if ACCT else True)]
    _lr(_d[_d["Account: ID"].isin(_mb["Account: ID"])], "Member of a locked hierarchy sits in a different book", "hierarchy goes to the parent's book")
# ---------------- save ----------------
import os
os.makedirs(OUT, exist_ok=True)
ENGINE_EXTRA = {}
if _a.method == "engine":   # Nov 3 fork: engine placement, no Fullcast step. Adds files; nothing above is changed.
    import engine_place
    _AG = {}
    _agsrc = df[df["_pass"] & df["_unit"].isin(set(h.hierarchy_id))].drop_duplicates("Account: ID").drop(columns=["uid"], errors="ignore").rename(columns={"_unit": "uid"}) if ACCT else m
    for (_u_, _g_), _n_ in _agsrc.groupby(["uid", "FY27 Global Geography Segment"]).size().items(): _AG.setdefault(_u_, {})[_g_] = int(_n_)   # per-account geography counts, for the alignment goals
    _AV = {}
    if VERT:   # Nov 12: per-account OWN vertical counts per family (accounts basis)
        for (_u_, _v_), _n_ in _agsrc.assign(_ov=_agsrc[VERT["source_column"]].str.strip()).groupby(["uid", "_ov"]).size().items(): _AV.setdefault(_u_, {})[_v_] = int(_n_)
    engine_place.AVERT = _AV
    _pl, _es, _diag, _ep = engine_place.run(h, inc, BOOK_INDEX, KEY, VERT, REGIONS, P, {**(SEG.get("engine_method") or {}), **(SEG.get("priorities") or {}), **_EP_OVR}, _AG)
    _pl.to_csv(f"{OUT}/engine_placement.csv", index=False); _es.to_csv(f"{OUT}/engine_book_summary.csv", index=False)
    if ACCT:
        _okf = set(h.hierarchy_id[~(h.seg_fail | h.cty_fail)]); _bk = df.drop_duplicates("Account: ID")
        _inb = lambda fr: fr["Book: Name"].str.contains(P["book_filter"]) & ~fr["Book: Name"].isin(SEG.get("exclude_books", []))
        _a1 = _bk[_bk["_unit"].isin(_okf) & _bk["_pass"]].copy(); _a1["Account: Ult Parent ID"] = _a1["_unit"]; _a1["source"] = np.where(_inb(_a1), "In-segment", "Family member outside the books (passes)")
        _a2 = acc[~acc.uid.isin(_okf)].drop(columns=["Account: Ult Parent ID"]).rename(columns={"uid": "Account: Ult Parent ID"}).copy(); _a2["source"] = "In-segment (parent fails; family leaves)"
        _a3 = inc.drop_duplicates("Account: ID").copy() if len(inc) else inc; _a3["source"] = "Incoming"
        _all = pd.concat([x[["Account: ID", "Account: Ult Parent ID", "child/parent", "Book: Name", "ASA New BEAR (Account Ext)", "source"]] for x in (_a1, _a2, _a3) if len(x)])
        _ap = pd.DataFrame({"account_id": _all["Account: ID"], "hierarchy_id": _all["Account: Ult Parent ID"], "role": _all["child/parent"], "fy27_book": _all["Book: Name"],
                            "account_bear": pd.to_numeric(_all["ASA New BEAR (Account Ext)"], errors="coerce").fillna(0), "source": _all["source"]})
        _ap = _ap.merge(_pl[["hierarchy_id", "proposed_book", "outcome"]], on="hierarchy_id", how="left"); _ap["proposed_book"] = _ap.proposed_book.fillna(""); _ap["outcome"] = _ap.outcome.fillna("Not in scope: parent outside this segment's books")
        _chk = _ap[_ap.source != "In-segment (parent fails; family leaves)"].groupby("hierarchy_id").agg(n=("account_id", "size"), b=("account_bear", "sum")).join(_pl.set_index("hierarchy_id")[["accounts", "hierarchy_bear"]], how="inner")
        _bad = _chk[((_chk.n - _chk.accounts).abs() > 0) | ((_chk.b - _chk.hierarchy_bear).abs() > 1)]
        print("ACCOUNT CHECK: hierarchies whose account rows differ from the engine totals:", len(_bad), "of", len(_chk))
        if len(_bad): print(_bad.head(10).to_string())
        ACCT_CHECK = dict(hierarchies_checked=int(len(_chk)), hierarchies_with_difference=int(len(_bad)))
    else:
        _ap = acc[["Account: ID", "uid", "child/parent", "Book: Name", "bear_acct"]].rename(columns={"Account: ID": "account_id", "uid": "hierarchy_id", "child/parent": "role", "Book: Name": "fy27_book", "bear_acct": "account_bear"})
        _ap = _ap.merge(_pl[["hierarchy_id", "proposed_book", "outcome"]], on="hierarchy_id", how="left"); _ap["proposed_book"] = _ap.proposed_book.fillna(""); _ap["outcome"] = _ap.outcome.fillna("Not in scope: parent outside this segment's books")

    _ap.to_csv(f"{OUT}/engine_account_placement.csv", index=False)
    if ACCT: SPLIT = _build_split(); SPLIT.to_csv(f"{OUT}/split_accounts.csv", index=False); print("SPLIT ACCOUNTS", len(SPLIT), "in", SPLIT.hierarchy_id.nunique(), "families")
    ENGINE_EXTRA = dict(method="engine", engine_params=_ep, engine_diag=_diag, account_check=(ACCT_CHECK if ACCT else None))
    print("ENGINE", _pl.outcome.value_counts().to_dict(), "bear in band:", int(_es.bear_in_band.sum()), "/", int((_es.target_bear == _es.target_bear).sum()), "customer families in band:", int(_es.customer_families_in_band.sum()), "within disruption cap:", int(_es.within_disruption_cap.sum()), "constrained:", int(_es.constrained.sum()), "accounts in band (info):", int(_es.accounts_in_band.sum()))
if ACCT and _a.method != "engine": SPLIT = _build_split(); SPLIT.to_csv(f"{OUT}/split_accounts.csv", index=False); print("SPLIT ACCOUNTS", len(SPLIT), "in", SPLIT.hierarchy_id.nunique(), "families")   # Carve-Fullcast lane: Split hierarchies list for the locking design review
if NEWLOCK: pd.DataFrame(LR, columns=["account_id","hierarchy_id","role","current_book","billing_country","fy28_segment","lock_text","finding","detail"]).to_csv(f"{OUT}/lock_review.csv", index=False)
import data_gaps
_hc = list(HARD.get("columns", [])) + list(HARD.get("nonblank_any", [])) + list(HARD.get("fp", {}).get("all_nonblank", [])) + ([HARD["gt"]["column"]] if "gt" in HARD else [])
data_gaps.run(df, m, P, BOOK_INDEX, _hc, f"{OUT}/data_gaps.csv")
bs.to_csv(f"{OUT}/book_summary.csv", index=False)
trace.to_csv(f"{OUT}/hierarchy_trace.csv", index=False)
acc_out.to_csv(f"{OUT}/account_makeup.csv", index=False)
lock_upload["segment"] = _SEGKEY; lock_upload["iteration"] = _a.iteration; lock_upload["iteration_date"] = __import__("datetime").date.today().isoformat()  # added Oct 29: identifies the run in the file
lock_upload.to_csv(f"{OUT}/fullcast_lock_upload.csv", index=False)
if _a.iteration: lock_upload.to_csv(f"{OUT}/{_SEGKEY}_{_a.iteration}_fullcast_lock_upload.csv", index=False)
mixed_list.to_csv(f"{OUT}/mixed_hierarchies_flagged.csv", index=False)
EXTRA = {}
if VERT:   # left-out hierarchies (no vertical): listed in full, counted per region, hard-locked ones called out
    _lo = h[h.no_vert][["hierarchy_id", "book", "acct_geo", "vert_raw", "accounts", "bear_total", "hard", "final_status"]].rename(columns={"book": "fy27_book", "vert_raw": "column_m_value", "hard": "hard_locked", "final_status": "final_outcome"})
    _lo.to_csv(f"{OUT}/left_out_hierarchies.csv", index=False)
    EXTRA = dict(left_out_hierarchies=int(len(_lo)), left_out_accounts=int(_lo.accounts.sum()), left_out_hard_locked=int(_lo.hard_locked.sum()),
                 left_out_by_geography=_lo.groupby("acct_geo").size().to_dict(), left_out_by_column_m_value=_lo.column_m_value.value_counts().to_dict(),
                 cell_target_bear=reg_target, cell_target_customers=reg_cust_target, ignored_lock_values=IGNORED_LOCK_VALUES)
    print("LEFT OUT", EXTRA["left_out_hierarchies"], "hierarchies,", EXTRA["left_out_accounts"], "accounts,", EXTRA["left_out_hard_locked"], "hard-locked")
def _sha256(_p):   # input record (added Oct 30): proves which files a run was built from; changes no result
    import hashlib; _h = hashlib.sha256()
    with open(_p, "rb") as _f:
        for _blk in iter(lambda: _f.read(1 << 20), b""): _h.update(_blk)
    return _h.hexdigest()
_INPUT_RECORD = dict(dbx_file=os.path.basename(DBX), dbx_sha256=_sha256(DBX), settings_file=os.path.basename(_a.segment), settings_sha256=_sha256(_a.segment), engine_file=os.path.basename(__file__), engine_sha256=_sha256(os.path.abspath(__file__)), overrides=list(_a.set))
json.dump(dict(rules_version=P["_rules_version"], lock_review_findings=(pd.Series([x["finding"] for x in LR]).value_counts().to_dict() if LR else {}), params=P, book_index=BOOK_INDEX, new_books=NEW_BOOKS, region_target_bear=reg_target,
               region_target_customers=reg_cust_target, incoming_accounts=int(len(inc)), incoming_bear=(inc.groupby("region").bear.sum().to_dict() if len(inc) else {}), checks=checks, invariants=inv,
               release_info={k: list(v) for k, v in rel_info.items()},
               inputs=_INPUT_RECORD, **EXTRA, **ENGINE_EXTRA), open(f"{OUT}/run_meta.json", "w"), indent=1, default=str)
try:  # stage tracking: a freshly built run is at stage 4 Review
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from set_stage import write_stage
    write_stage(OUT, 4, "Locking design review; lock file push in progress")
except Exception as _e: print("stage.json not written:", _e)
print("CHECKS", checks)
print("INVARIANTS", inv)
print("REGION TARGETS", {k: (round(v) if v == v else None) for k, v in reg_target.items()})   # Nov 11: a region with no books has a NaN target (ENT MX); do not crash on the print
print(bs[["book", "region", "fy27_hierarchies", "forced_total", "hard_total", "soft_needed", "soft_placed", "retained_pct", "max_disruption_pct", "retained_bear_vs_target", "flag_count"]].round(3).to_string())
