import json, sys
import pandas as pd, numpy as np, xlsxwriter

SRC, OUT = sys.argv[1], sys.argv[2]
bs = pd.read_csv(f"{SRC}/book_summary.csv", keep_default_na=False, na_values=[""])
tr = pd.read_csv(f"{SRC}/hierarchy_trace.csv", keep_default_na=False)
ac = pd.read_csv(f"{SRC}/account_makeup.csv", keep_default_na=False)
lk = pd.read_csv(f"{SRC}/fullcast_lock_upload.csv", keep_default_na=False)
meta = json.load(open(f"{SRC}/run_meta.json"))
_P = meta.get("params", meta)
SEGLAB = _P.get("segment_label") or _P.get("segment_name") or "segment"
ITER = _P.get("_iteration", "")
P = meta["params"]
NEW = meta.get("rules_version") == "lock-rules-2026-10-30"   # new lock rules: account / family lock reason columns, honored locks

ac = ac[["account_id", "hierarchy_id", "role", "customer", "account_bear", "billing_state", "hierarchy_outcome",
         "account_outcome", "reason_code", "fy27_book", "book_after_locks", "fy28_segment", "billing_country",
         "hierarchy_bear", "active_acv_usd"] + (["account_lock_reason", "family_lock_reason", "lock_honored"] if NEW else [])]
tr = tr[["hierarchy_id", "fy27_book", "region", "accounts", "bear", "customer", "acct_geo", "geo_aligned", "has_quebec",
         "bear_tier", "fy28_segment", "country", "step3_forced", "step4_hard_lock", "gt_overrides_segment_country",
         "step5_release", "step7_soft_lock", "soft_source", "final_outcome", "reason_code", "final_book_if_locked"] + (["family_lock_reason", "lock_not_honored"] if NEW else [])]

wb = xlsxwriter.Workbook(OUT, {"nan_inf_to_errors": True})
for _n in ["README","Book_Summary","Hierarchy_Trace","Account_Makeup","Lock_Upload"] + (["Lock_Review"] if NEW else []) + ["Parameters"]: wb.add_worksheet(_n)
F = lambda **k: wb.add_format({"font_name": "Arial", "font_size": 10, **k})
f_base = F(); f_int = F(num_format="#,##0"); f_pct = F(num_format="0.0%"); f_pct0 = F(num_format="0%"); f_dec = F(num_format="0.00")
f_wrap = F(text_wrap=True, valign="top")
f_title = F(bold=True, font_size=14); f_h2 = F(bold=True, font_size=11); f_note = F(italic=True, font_color="#555555")
GRP = {"Book": "#1F3864", "FY27 current": "#2F5597", "Forced moves out": "#C55A11", "Hard locks": "#548235",
       "Sizing review: BEAR": "#7030A0", "Sizing review: customers": "#7030A0", "Sizing flags (outlier steps 4 to 6)": "#BF8F00",
       "Stratified soft-lock fill": "#0E7C86", "By BEAR tier": "#0E7C86", "By customer mix": "#0E7C86", "By geography": "#0E7C86",
       "Final: after locks (before Fullcast balances)": "#1F3864", "Flags": "#C00000"}
cols = [  # (group, field, label, kind)
    ("Book", "book", "Book", "txt"), ("Book", "region", "Region", "txt"), ("Book", "new_book", "New book", "txt"),
    ("FY27 current", "fy27_hierarchies", "Hierarchies", "int"), ("FY27 current", "fy27_accounts", "Accounts", "int"),
    ("Forced moves out", "forced_segment", "FY28 segment", "int"), ("Forced moves out", "forced_geography", "FY28 country", "int"),
    ("Forced moves out", "forced_quebec", "Quebec placement", "int"), ("Forced moves out", "forced_total", "Total", "int"),
    ("Forced moves out", "forced_pct", "% of book", "pct"),
    ("Hard locks", "hard_gt", "Honored hard lock" if NEW else "GT", "int"), *([] if NEW else [("Hard locks", "hard_fp", "FP", "int")]), ("Hard locks", "hard_total", "Total", "int"),
    ("Sizing review: BEAR", "fy27_bear", "FY27 BEAR", "int"), ("Sizing review: BEAR", "bear_after_forced", "BEAR after forced", "int"),
    ("Sizing review: BEAR", "region_target_bear", "Region target", "int"), ("Sizing review: BEAR", "band_low", "Band low (-5%)", "int"),
    ("Sizing review: BEAR", "band_high", "Band high (+5%)", "int"), ("Sizing review: BEAR", "bear_after_forced_vs_target", "After forced vs target", "pct"),
    ("Sizing review: customers", "fy27_customers", "FY27 customers", "int"), ("Sizing review: customers", "customers_after_forced", "After forced", "int"),
    ("Sizing flags (outlier steps 4 to 6)", "free_room_pct", "Free room % of N", "pct"),
    ("Sizing flags (outlier steps 4 to 6)", "pool_vs_need", "Pool / soft needed", "dec"),
    ("Sizing flags (outlier steps 4 to 6)", "released", "Released (over band)", "int"),
    ("Stratified soft-lock fill", "retained_required", "Retained needed (60%)", "int"), ("Stratified soft-lock fill", "soft_needed", "Soft locks needed", "int"),
    ("Stratified soft-lock fill", "eligible_pool_non_qc", "Pool: non-Quebec", "int"), ("Stratified soft-lock fill", "eligible_pool_qc", "Pool: Quebec", "int"),
    ("Stratified soft-lock fill", "soft_placed", "Soft locks placed", "int"), ("Stratified soft-lock fill", "soft_placed_non_qc", "of which non-Quebec", "int"),
    ("Stratified soft-lock fill", "soft_placed_qc", "of which Quebec", "int"), ("Stratified soft-lock fill", "every_nth", "Every Nth", "dec"),
    ("By BEAR tier", "soft_low", "Low", "int"), ("By BEAR tier", "soft_mid", "Mid", "int"), ("By BEAR tier", "soft_high", "High", "int"),
    ("By customer mix", "soft_customers", "Customers", "int"), ("By customer mix", "soft_prospects", "Prospects", "int"),
    ("By geography", "soft_geo_aligned", "Geo aligned", "int"), ("By geography", "soft_geo_not", "Not aligned", "int"),
    ("Final: after locks (before Fullcast balances)", "retained_hier", "Retained hierarchies", "int"),
    ("Final: after locks (before Fullcast balances)", "retained_pct", "Retained %", "pct"),
    ("Final: after locks (before Fullcast balances)", "max_disruption_pct", "Max disruption %", "pct"),
    ("Final: after locks (before Fullcast balances)", "retained_bear", "Retained BEAR", "int"),
    ("Final: after locks (before Fullcast balances)", "retained_bear_vs_target", "Retained vs target", "pct"),
    ("Final: after locks (before Fullcast balances)", "bear_gap_for_fullcast", "BEAR gap for Fullcast to fill", "int"),
    ("Final: after locks (before Fullcast balances)", "unlocked_bear_available", "Unlocked BEAR available", "int"),
    ("Final: after locks (before Fullcast balances)", "retained_customers", "Retained customers", "int"),
    ("Final: after locks (before Fullcast balances)", "retained_cust_vs_avg", "Cust vs avg", "pct"),
    ("Final: after locks (before Fullcast balances)", "retained_geo_aligned_pct", "Geo aligned %", "pct"),
    ("Flags", "flag_new_book_allocations", "New book allocations", "flag"), ("Flags", "flag_gt_account_size", "Locked account size" if NEW else "GT account size", "flag"),
    ("Flags", "flag_disruption_limit_risk", "Disruption limit risk", "flag"), ("Flags", "flag_bear_customer_edge", "BEAR / customer edge", "flag"),
    ("Flags", "flag_data_flags", "Data flags", "flag"),
]
# ---------------- README ----------------
ws = wb.get_worksheet_by_name("README"); ws.hide_gridlines(2); ws.set_column(0, 0, 3); ws.set_column(1, 1, 120)
lines = [
    (f"FY28 {SEGLAB} carve: soft-lock build, {ITER or 'run'} (Oct 29)", f_title),
    ("Read-only on DBX_27Oct and the Fullcast plan. Nothing here has been uploaded to Fullcast.", f_note), ("", f_base),
    ("Tabs", f_h2),
    ("Book_Summary: one row per book, left to right in process order (FY27 current > forced moves > hard locks > sizing review > flags > stratified fill > final). The 6 new books are listed with zero hierarchies.", f_wrap),
    ("To see one book: filter fy27_book (before) or book_after_locks (after) on Account_Makeup, or fy27_book on Hierarchy_Trace. The published page adds a pick-a-book view and charts.", f_wrap),
    ("Hierarchy_Trace: one row per ultimate parent (4,068), with the outcome of every step: forced move, hard lock, release, soft lock, final outcome and reason code.", f_wrap),
    ("Account_Makeup: one row per account (4,788) with its hierarchy outcome and account outcome. Filter by fy27_book or book_after_locks.", f_wrap),
    ("Lock_Upload: the Fullcast lock file (account, book node, lock type, account lock reason, family lock reason, lock honored). Hard and soft locks only. Account lock reason is the account's own text from the hard-lock column; family lock reason is the reason at ultimate-parent level (the parent's text, or the locked children's texts joined; soft locks show the soft-lock rule)." if NEW else "Lock_Upload: the Fullcast lock file (account, book node, lock type, reason). Hard and soft locks only.", f_wrap),
    ("Parameters: every parameter, the Book Index mapping used, region targets and the build checks.", f_wrap), ("", f_base),
    ("How to read the numbers", f_h2),
    ("Counts are hierarchies (one per ultimate parent). The 40% cap is measured on hierarchies. Retained = hard locks + soft locks, so max disruption = 1 - retained %.", f_wrap),
    ("'After' means after locks and before Fullcast balances. Fullcast decides where unlocked and forced hierarchies land, so final BEAR and customer counts per book come from the post-balance check, not from this run.", f_wrap),
    ("BEAR target per book = in-scope BEAR in the region (not forced out of segment or country) divided by the populated books in that region. Parameter include_new_books_in_target switches the new empty books into the divisor.", f_wrap),
    ("Geography alignment uses the account's FY27 Global Geography (East/West) against the book's region from the Book Index, because Book: Sub Geo is empty in the export.", f_wrap),
    ("Stratified rule: the pool (not hard, not forced, not released) is sorted by BEAR and every Nth hierarchy is kept so retained hierarchies span the whole BEAR range. Inside each step, customer mix is kept near the book's own share, then geo-aligned is preferred. Quebec hierarchies are soft-locked only in Quebec books, after non-Quebec.", f_wrap),
    ("Release marking (outlier step 5): an over-band book releases its largest non-locked hierarchies until the excess BEAR is covered, never so many that 60% retained becomes unreachable.", f_wrap),
]
for i, (t, f) in enumerate(lines): ws.write(i + 1, 1, t, f)

# ---------------- Book_Summary ----------------
ws = wb.get_worksheet_by_name("Book_Summary")
ws.freeze_panes(2, 1)
ws.set_row(0, 22); ws.set_row(1, 44)
c0 = 0; i = 0
groups = []
for g, fld, lab, kind in cols:
    if not groups or groups[-1][0] != g: groups.append([g, i, i])
    else: groups[-1][2] = i
    i += 1
for g, a, b in groups:
    fmt = F(bold=True, font_color="white", bg_color=GRP[g], align="center", valign="vcenter", border=1)
    if a == b: ws.write(0, a, g, fmt)
    else: ws.merge_range(0, a, 0, b, g, fmt)
hfmt = F(bold=True, text_wrap=True, align="center", valign="vcenter", bg_color="#F2F2F2", border=1)
kinds = {"txt": f_base, "int": f_int, "pct": f_pct, "dec": f_dec, "flag": f_wrap}
widths = {"txt": 20, "int": 11, "pct": 10, "dec": 9, "flag": 38}
for j, (g, fld, lab, kind) in enumerate(cols):
    ws.write(1, j, lab, hfmt)
    ws.set_column(j, j, widths[kind] if fld != "book" else 22)
for r, row in bs.iterrows():
    for j, (g, fld, lab, kind) in enumerate(cols):
        v = row[fld]
        if kind == "flag": ws.write(r + 2, j, "" if pd.isna(v) else v, f_wrap)
        elif pd.isna(v) or v == "": ws.write_blank(r + 2, j, None, f_base)
        elif kind == "txt": ws.write(r + 2, j, v, f_base)
        else: ws.write_number(r + 2, j, float(v), kinds[kind])
n = len(bs)
colidx = {fld: j for j, (g, fld, lab, k) in enumerate(cols)}
def col_letter(j):
    s = ""; j += 1
    while j: j, rem = divmod(j - 1, 26); s = chr(65 + rem) + s
    return s
red = F(bg_color="#F8CBAD"); amber = F(bg_color="#FFE699"); green = F(bg_color="#C6E0B4")
def rng(fld): L = col_letter(colidx[fld]); return f"{L}3:{L}{n+2}"
ws.conditional_format(rng("forced_pct"), {"type": "cell", "criteria": ">", "value": P["forced_pct_flag"], "format": amber})
ws.conditional_format(rng("free_room_pct"), {"type": "cell", "criteria": "<", "value": P["free_room_flag"], "format": amber})
ws.conditional_format(rng("pool_vs_need"), {"type": "cell", "criteria": "<", "value": P["pool_ratio_flag"], "format": amber})
ws.conditional_format(rng("retained_pct"), {"type": "cell", "criteria": "<", "value": P["retained_target"] - 1e-9, "format": red})
ws.conditional_format(rng("max_disruption_pct"), {"type": "cell", "criteria": ">", "value": P["disruption_cap"] + 1e-9, "format": red})
for fld in ["bear_after_forced_vs_target", "retained_bear_vs_target"]:
    ws.conditional_format(rng(fld), {"type": "cell", "criteria": "between", "minimum": -P["bear_band"], "maximum": P["bear_band"], "format": green})
ws.conditional_format(rng("retained_bear_vs_target"), {"type": "cell", "criteria": ">", "value": P["bear_band"], "format": red})
ws.conditional_format(rng("bear_after_forced_vs_target"), {"type": "cell", "criteria": ">", "value": P["bear_band"], "format": amber})
ws.conditional_format(rng("retained_cust_vs_avg"), {"type": "cell", "criteria": "not between", "minimum": -P["cust_dev_flag"], "maximum": P["cust_dev_flag"], "format": amber})
for fld in ["flag_new_book_allocations", "flag_gt_account_size", "flag_disruption_limit_risk", "flag_bear_customer_edge", "flag_data_flags"]:
    ws.conditional_format(rng(fld), {"type": "no_blanks", "format": amber})
ws.autofilter(1, 0, n + 1, len(cols) - 1)
# totals row
tr_row = n + 2
ws.write(tr_row, 0, "Total (existing books)", F(bold=True))
for fld in ["fy27_hierarchies", "fy27_accounts", "forced_segment", "forced_geography", "forced_quebec", "forced_total", "hard_gt"] + ([] if NEW else ["hard_fp"]) + ["hard_total",
            "fy27_bear", "bear_after_forced", "fy27_customers", "customers_after_forced", "retained_required", "soft_needed", "eligible_pool_non_qc",
            "eligible_pool_qc", "soft_placed", "soft_placed_non_qc", "soft_placed_qc", "soft_low", "soft_mid", "soft_high", "soft_customers", "soft_prospects",
            "soft_geo_aligned", "soft_geo_not", "retained_hier", "retained_bear", "retained_customers", "released"]:
    L = col_letter(colidx[fld]); ws.write_formula(tr_row, colidx[fld], f"=SUM({L}3:{L}{n+2})", F(bold=True, num_format="#,##0"))

# ---------------- other data tabs ----------------
def dump(name, df, widths=None, fmts=None, autofilter=True):
    w = wb.get_worksheet_by_name(name); w.freeze_panes(1, 0)
    for j, c in enumerate(df.columns): w.write(0, j, c, hfmt); w.set_column(j, j, (widths or {}).get(c, 16))
    for r, row in enumerate(df.itertuples(index=False)):
        for j, v in enumerate(row):
            if isinstance(v, (int, float, np.integer, np.floating)) and not (isinstance(v, float) and np.isnan(v)):
                w.write_number(r + 1, j, float(v), (fmts or {}).get(df.columns[j], f_base))
            else: w.write(r + 1, j, "" if (isinstance(v, float) and np.isnan(v)) else v, f_base)
    if autofilter: w.autofilter(0, 0, len(df), len(df.columns) - 1)
    return w
ws_tr = dump("Hierarchy_Trace", tr, {"hierarchy_id": 20, "fy27_book": 22, "final_outcome": 28, "reason_code": 40, "soft_source": 28, "final_book_if_locked": 22}, {"bear": f_int})
ws_ac = dump("Account_Makeup", ac, {"account_id": 20, "hierarchy_id": 20, "hierarchy_outcome": 28, "account_outcome": 34, "reason_code": 40, "fy27_book": 22, "book_after_locks": 22}, {"account_bear": f_int, "hierarchy_bear": f_int, "active_acv_usd": f_int})
ws_lk = dump("Lock_Upload", lk, {"account_id": 22, "book_node": 24, "lock_type": 12, "reason": 50, "account_lock_reason": 46, "family_lock_reason": 60, "lock_honored": 40})
if NEW:
    _lr = pd.read_csv(f"{SRC}/lock_review.csv", keep_default_na=False)
    dump("Lock_Review", _lr, {"account_id": 22, "hierarchy_id": 22, "current_book": 24, "lock_text": 46, "finding": 60, "detail": 60})

# ---------------- Parameters ----------------
pw = wb.get_worksheet_by_name("Parameters"); pw.set_column(0, 0, 38); pw.set_column(1, 1, 60); pw.set_column(2, 4, 18)
pw.write(0, 0, f"Parameters ({SEGLAB})", f_title)
r = 2
for k, v in P.items(): pw.write(r, 0, k, f_base); pw.write(r, 1, str(v), f_base); r += 1
r += 1; pw.write(r, 0, "Book Index mapping used", f_h2); r += 1
for b, g in meta["book_index"].items(): pw.write(r, 0, b, f_base); pw.write(r, 1, g + (" (new, empty)" if b in meta["new_books"] else ""), f_base); r += 1
r += 1; pw.write(r, 0, "Region target BEAR per book", f_h2); r += 1
for k, v in meta["region_target_bear"].items(): pw.write(r, 0, k, f_base); pw.write_number(r, 1, v, f_int); r += 1
r += 1; pw.write(r, 0, "Checks vs last night's baseline (0 = match)", f_h2); r += 1
for c in meta["checks"]: pw.write(r, 0, c[0], f_base); pw.write_number(r, 1, c[2], f_dec); r += 1
r += 1; pw.write(r, 0, "Invariants", f_h2); r += 1
for c in meta["invariants"]: pw.write(r, 0, c[0], f_base); pw.write_number(r, 1, c[1], f_int); r += 1

wb.get_worksheet_by_name("Book_Summary").activate()
wb.close()
print("ok", OUT)
