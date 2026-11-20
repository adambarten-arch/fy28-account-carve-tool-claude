"""Nov 14: account-level Carve-Fullcast proposal figures per book, in the same field names as the Carve-Vibe book rows (so the Fullcast
Proposal View tabs reuse the Vibe layout). Built from the run's own audit-time snapshot: fullcast_accounts.json (Fullcast placement; Unassigned accounts are left out),
engine_account_placement.csv, engine_placement.csv, engine_book_summary.csv, account_makeup.csv and fullcast_lock_upload.csv.
Rules (Adam, Nov 14): a family sits in the book Fullcast holds its ultimate parent in (a split family counts once, there);
disruption is ultimate-parent level: an FY27 family is disrupted when its parent's book in Fullcast is not its FY27 book; % is by family;
locked = families with a lock row (hard or soft) for a book that sit in that book in Fullcast; shown as two columns, Hard locked (a Hard row) and Soft locked (the rest); hard-locked families count as retained.
returns {book: {...}} and a run-level dict."""
import json, os
import pandas as pd, numpy as np
def build(run, nodes):
    fa = f"{run}/fullcast_accounts.json"; lkf = f"{run}/fullcast_lock_upload.csv"
    need = [fa, lkf, f"{run}/engine_account_placement.csv", f"{run}/engine_placement.csv", f"{run}/engine_book_summary.csv", f"{run}/account_makeup.csv"]
    if not all(os.path.exists(p) for p in need): return None, None
    FA = json.load(open(fa)); fc = {}
    for bk, lst in FA.items():
        if bk.startswith("_") or bk not in nodes: continue
        for a in lst: fc[a[0]] = bk
    unassigned = len(FA.get("_unassigned", []))
    ap = pd.read_csv(f"{run}/engine_account_placement.csv"); pl = pd.read_csv(f"{run}/engine_placement.csv"); bsum = pd.read_csv(f"{run}/engine_book_summary.csv")
    mk = pd.read_csv(f"{run}/account_makeup.csv", usecols=["account_id", "customer"]).drop_duplicates("account_id")
    LK = pd.read_csv(lkf, keep_default_na=False)
    ap = ap.merge(mk, on="account_id", how="left").merge(pl[["hierarchy_id", "balance_group"]].drop_duplicates("hierarchy_id"), on="hierarchy_id", how="left")
    _pc = pl.drop_duplicates("hierarchy_id").set_index("hierarchy_id").customer
    ap["is_cust"] = np.where(ap.customer.isna(), ap.hierarchy_id.map(_pc).fillna(0).astype(float) > 0, ap.customer.astype(str).str.lower().eq("customer")).astype(bool)
    ap["cell_v"] = ap.balance_group.astype(str).str.split("|").str[0]; ap["cell_r"] = ap.balance_group.astype(str).str.split("|").str[-1]
    ap["fc_book"] = ap.account_id.map(fc)
    # Nov 20 (Adam): a "<parent id>|S" unit (passing accounts of a failing or missing parent) has no account id of its own; its Fullcast book is the most common Fullcast book among its passing accounts.
    _apb = ap.assign(_b=ap.account_id.map(fc)).dropna(subset=["_b"])
    _smode = _apb[_apb.hierarchy_id.astype(str).str.endswith("|S")].groupby("hierarchy_id")["_b"].agg(lambda s: s.mode().iloc[0])
    fam_fc = {h: (_smode.get(h) if str(h).endswith("|S") else fc.get(h)) for h in pl.hierarchy_id}   # family -> the book Fullcast holds its ultimate parent in
    pl["fc_book"] = pl.hierarchy_id.map(fam_fc)
    lock_fam = {}; hard_fam = {}                                                          # (book, parent) with a lock row; and those with a Hard row (Nov 14: hard and soft shown apart)
    for r in LK.itertuples():
        lock_fam.setdefault(r.book_node, set()).add(str(r.ultimate_parent_id))
        if r.lock_type == "Hard": hard_fam.setdefault(r.book_node, set()).add(str(r.ultimate_parent_id))
    cap = bsum.set_index("book").disruption_cap.to_dict(); bg = bsum.set_index("book").balance_group.to_dict()
    out = {}
    for bk in nodes:
        bv, br = str(bg.get(bk, "")).split("|")[0], str(bg.get(bk, "")).split("|")[-1]
        g = ap[ap.fc_book == bk]; known = g[g.balance_group.notna()]; cu = g[g.is_cust]; n = max(len(known), 1)
        fams = pl[pl.fc_book == bk]; nf_ = max(len(fams), 1); fb = fams.balance_group.astype(str)
        fv = (fb.str.split("|").str[0] == bv); fg = (fb.str.split("|").str[-1] == br)
        f27 = pl[pl.current_book == bk]; dis = int((f27.fc_book != bk).sum())
        _pid = lambda h: str(h)[:-2] if str(h).endswith("|S") else str(h)   # Nov 20: lock rows carry the real parent id for a |S unit
        lk = lock_fam.get(bk, set()); locked = int(sum(1 for h in fams.hierarchy_id if _pid(h) in lk))
        hk = hard_fam.get(bk, set()); hard_n = int(sum(1 for h in fams.hierarchy_id if _pid(h) in hk))
        # Nov 16 (tentative SOP Decisions 1 and 9, pairing 2): families counted in EVERY book that holds one of their accounts (the sheet's COUNTUNIQUE rule); family customer BEAR sits once, in the ultimate parent's book.
        _fh = g.hierarchy_id.dropna().unique(); _fc_any = pl[pl.hierarchy_id.isin(_fh)]
        _fam_cust_any = int((_fc_any.customer.astype(float) > 0).sum()); _cbf = round(float(fams[fams.customer.astype(float) > 0].hierarchy_bear.sum()), 2)
        out[bk] = dict(fam_total_any=int(len(_fc_any)), fam_cust_any=_fam_cust_any, cust_bear_fam=_cbf, proposed_hierarchies=int(len(fams)), cust_accounts=int(len(cu)), cust_bear=round(float(cu.account_bear.sum()), 2), unmatched_accounts=int(sum(1 for v in fc.values() if v == bk) - len(g)),
                       vert_align=round(float((known.cell_v == bv).sum() / n), 4), geo_align=round(float((known.cell_r == br).sum() / n), 4),
                       geo_vert_align=round(float(((known.cell_v == bv) & (known.cell_r == br)).sum() / n), 4),
                       vertical_aligned_fam_pct=round(float(fv.sum() / nf_), 4), geo_aligned_fam_pct=round(float(fg.sum() / nf_), 4), geo_vert_aligned_fam_pct=round(float((fv & fg).sum() / nf_), 4),
                       fy27_hierarchies=int(len(f27)), moved_out=dis, left_segment=int((f27.fc_book.isna() & (f27.fc_book != bk)).sum()), locked_hierarchies=locked, hard_locked_hierarchies=hard_n, soft_locked_hierarchies=locked - hard_n, disruption_pct=(round(dis / len(f27), 4) if len(f27) else None),
                       disruption_cap=float(cap.get(bk, 0.5)), engine_balance_group=bg.get(bk))
    meta = dict(fc_unassigned=unassigned, fc_accounts_total=len(fc), fc_not_in_engine=int(len(set(fc) - set(ap.account_id))))
    return out, meta
if __name__ == "__main__":
    import sys
    A = json.load(open(sys.argv[1] + "/fullcast_audit.json"))["nodes"]; o, m = build(sys.argv[1], A); print(m); import itertools
    for k, v in itertools.islice((o or {}).items(), 3): print(k, v)
