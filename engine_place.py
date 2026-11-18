"""Engine placement method v2 (Nov 4). Places every in-scope family (hierarchy) into a book itself, with no Fullcast step.
Priority order (Adam, Nov 4): 1 hard locks never move; 2 disruption cap (families leaving / current families; hard locks count as retained);
3 geography and 4 vertical are placement preferences that BEAR can outrank (geo only into a NEIGHBOR region, never a non-adjacent one;
vertical only for MM US / COR US); 5 BEAR balance (weight w_bear); 6 customer-family balance (weight w_fam). Account count is information only.
Phase A balances each home cell (vertical x region, or region) on weighted BEAR + customer families. Phase B trades across cells only for
books still outside the BEAR band, in this order: other vertical in the same region, neighbor region same vertical, neighbor region other vertical.
Nov 9 addition: per-book alignment goals (vert_align_goal for MM US / COR US, geo_align_goal for all segments; share of a book's accounts, None = off). The disruption cap still wins; pins
prefer aligned families; a vertical / neighbor trade is allowed only if both books stay at or above the goal for the dimension it changes; BEAR and customer balance rank the allowed moves.
Settings come from segment JSON "priorities" (weights, bands, adjacency); every value is recorded in run_meta. Pure python."""
import math, bisect, random
import pandas as pd

DEFAULTS = dict(w_bear=3.0, w_fam=1.0, fam_band=0.10, count_band=0.10, lam=0.02, max_iter=3000, swap_sample=40, pair_width=8,
                cross_region=True, trade_vertical=True, trade_iter=600, adjacency={}, vert_align_goal=None, geo_align_goal=None, pin_repair=False,
                ranking="smallest_over_band", release_over_band=False, rank_seed=7, align_basis="families", vert_align_goal_fam=None, geo_align_goal_fam=None)   # Nov 11: soft-lock ranking and over-band release settings. Vibe default = smallest_over_band (best score in the SEL US matrix, Nov 11); ranking="stratified" reproduces the earlier behaviour exactly


def _choose(us, k, avg):
    us = sorted(us, key=lambda x: x["bear"]); n = len(us)
    if k <= 0 or n == 0: return []
    if k >= n: return us
    med = us[n // 2]["bear"]
    if avg < med: return us[:k]
    return [us[int((i + 0.5) * n / k)] for i in range(k)]


RANKINGS = ("stratified", "smallest_over_band", "target_seeking", "highest_first", "random")


def _rank(us, k, avg, mode="stratified", over_band=False, over_tgt=False, rng=None):
    """Which k families a book keeps. stratified = the original pick (_choose); smallest_over_band = smallest-BEAR first only in books above their band top;
    target_seeking = smallest first in books above target, largest first in books below target; highest_first; random (seeded)."""
    n = len(us)
    if k <= 0 or n == 0: return []
    if k >= n: return us
    if mode == "smallest_over_band" and over_band: return sorted(us, key=lambda x: x["bear"])[:k]
    if mode == "target_seeking": s_ = sorted(us, key=lambda x: x["bear"]); return s_[:k] if over_tgt else s_[::-1][:k]
    if mode == "highest_first": return sorted(us, key=lambda x: -x["bear"])[:k]
    if mode == "random": return rng.sample(list(us), k)
    return _choose(us, k, avg)


def _run(h, inc, BOOK_INDEX, KEY, VERT, REGIONS, P, ep=None, AGEO=None, pin_need=None):
    ep = {**DEFAULTS, **(ep or {})}
    RK = ep.get("ranking") or "smallest_over_band"; assert RK in RANKINGS, RK
    RNG = random.Random(int(ep.get("rank_seed", 7))); RK_ST = {}
    def _g(x):
        if x in (None, ""): return None
        x = float(x); return x / 100.0 if x > 1 else x
    gv = _g(ep.get("vert_align_goal")) if VERT else None; gg = _g(ep.get("geo_align_goal"))
    ep["geo_align_assumed"] = False
    # Nov 17 (Owner): a blank geography goal is off; no 75% is assumed. Neighbor regions then open freely and BEAR decides (as before Nov 11). geo_align_assumed stays False.
    ep["vert_align_goal"], ep["geo_align_goal"] = gv, gg
    ep["vert_align_goal_fam"] = _g(ep.get("vert_align_goal_fam")) if VERT else None; ep["geo_align_goal_fam"] = _g(ep.get("geo_align_goal_fam"))
    # Nov 17 (Owner): a blank family geography goal is off, same as the accounts goal.  # Nov 12: goals on the aggregated-family basis (separate fields on the intake; blank = off); used only for the goal-met check when the basis is families
    ep["align_basis"] = "families" if str(ep.get("align_basis", "families")).lower().startswith("fam") else "accounts"
    FAM = ep["align_basis"] == "families"
    if FAM: gv, gg = ep["vert_align_goal_fam"], ep["geo_align_goal_fam"]   # Nov 12: the chosen basis drives everything: on the aggregated-family basis the family goals gate trades and decide the goal check; the total-accounts goals are recorded but not used   # Nov 12: which pair the goal-met check and headline use: "accounts" = total accounts, "families" = aggregated family (a family counts when any of its accounts matches; denominator = the book's hierarchies). Trade gating stays on account counts.
    wb, wf = float(ep["w_bear"]), float(ep["w_fam"])
    def _f(b, f, T, F):
        return wb * ((b / T - 1.0) ** 2 if T > 0 else 0.0) + wf * ((f / F - 1.0) ** 2 if F > 0 else 0.0)
    adj = {r: set(v) for r, v in ep["adjacency"].items()}
    for r, v in list(adj.items()):
        for x in v: adj.setdefault(x, set()).add(r)
    def parts(g): return tuple(g.split("|")) if (VERT and "|" in g) else (None, g)
    books = list(BOOK_INDEX)
    gbooks = {}
    for b in books: gbooks.setdefault(KEY(b), []).append(b)
    qc_tok = P.get("quebec_book_token", "_QC_")
    qc_books = set(P.get("quebec_books", []))   # Nov 17: optional list of Quebec books that carry no token in the name (ENT CA 4000, 4002)
    orig_n = h.groupby("book").size().to_dict()
    cap = float(P.get("disruption_cap", 1 - P.get("retained_target", 0.5)))
    req = {b: math.ceil((1 - cap) * orig_n.get(b, 0) - 1e-9) for b in books}   # floor on families that stay = (1 - disruption cap) x current families
    load_b = {b: 0.0 for b in books}; load_a = {b: 0 for b in books}; load_n = {b: 0 for b in books}; LD = load_n if FAM else load_a; load_f = {b: 0 for b in books}; fixed_cnt = {b: 0 for b in books}
    placed = {}; meta = {}; cls = {}; units = []; floaters = []

    # ---- alignment helpers (account-count basis): a hierarchy's accounts are vertically aligned with a book when its vertical equals the book's;
    # geo aligned = its accounts whose own geography equals the book's region (per account, from AGEO) ----
    vert_of = dict(zip(h.hierarchy_id, h.vertical)) if VERT else {}
    geo_of = dict(AGEO) if AGEO else {}
    for _hid, _g0, _n0 in h[["hierarchy_id", "acct_geo", "accounts"]].itertuples(index=False): geo_of.setdefault(_hid, {_g0: int(_n0)})
    if inc is not None and len(inc):
        if VERT: vert_of.update(inc.groupby("Account: Ult Parent ID").vertical.first().to_dict())
        for _uid, _s in inc.groupby("Account: Ult Parent ID"): geo_of[_uid] = _s.region.value_counts().to_dict()
    _pc = {}
    def _bp(b):
        if b not in _pc: _pc[b] = parts(KEY(b))
        return _pc[b]
    av_of = {k: dict(v) for k, v in (globals().get("AVERT") or {}).items()} if VERT else {}   # Nov 12: accounts basis uses each account's OWN vertical (per-account counts per family, like geography)
    if VERT:
        for _hid, _v0, _n0 in h[["hierarchy_id", "vertical", "accounts"]].itertuples(index=False): av_of.setdefault(_hid, {_v0: int(_n0)})   # fallback: whole family on its parent's vertical when per-account data is missing
        if inc is not None and len(inc):
            for _uid, _s in inc.groupby("Account: Ult Parent ID"): av_of[_uid] = (_s["own_vert"] if "own_vert" in _s else _s["vertical"]).value_counts().to_dict()
    def _avp(hid, b):   # family basis: the family's vertical is its ultimate parent's; returns the family's account count when that matches the book (count > 0 means aligned)
        v = vert_of.get(hid, "")
        return meta[hid][1] if (v and v == _bp(b)[0]) else 0
    def _av(hid, b): return int(av_of.get(hid, {}).get(_bp(b)[0], 0))   # accounts basis: accounts of the family whose OWN vertical equals the book's (used for reporting and the account-basis goal)
    def _ag(hid, b): return int(geo_of.get(hid, {}).get(_bp(b)[1], 0))
    pgeo_of = dict(zip(h.hierarchy_id, h.acct_geo))   # Nov 12: aggregated-family geo = the ultimate parent's own geography (like vertical)
    if inc is not None and len(inc):
        for _uid, _s in inc.groupby("Account: Ult Parent ID"): pgeo_of.setdefault(_uid, _s.region.value_counts().index[0])
    def _agf(hid, b): return 1 if pgeo_of.get(hid, "") == _bp(b)[1] else 0   # family counts once when its ultimate parent sits in the book's region
    def al_v(hid, b): return (1 if _avp(hid, b) > 0 else 0) if FAM else _av(hid, b)   # basis-aware: a family counts once on the aggregated-family basis
    def al_g(hid, b): return _agf(hid, b) if FAM else _ag(hid, b)
    UW = (lambda u: 1) if FAM else (lambda u: u["acc"])   # weight of a unit in the goal denominator
    fav = {b: 0 for b in books}; fag = {b: 0 for b in books}; held = set()
    def _pin_pick(b, cand, k, avg):   # BEAR-spaced pick by default; a book that fell short of a goal in the previous pass swaps in more aligned families until its shortfall is covered
        base = _rank(cand, k, avg, RK, *RK_ST.get(b, (False, False)), RNG); nd = (pin_need or {}).get(b)
        if not nd or (gv is None and gg is None): return base
        nv, ng = nd; ids = {id(u) for u in base}; P_ = list(base); Q = [u for u in cand if id(u) not in ids]
        def a_(u): return (al_v(u["hid"], b) if gv is not None else 0, al_g(u["hid"], b) if gg is not None else 0)
        def val(u): x = a_(u); return (x[0] if nv > 0 else 0) + (x[1] if ng > 0 else 0)
        while (nv > 0 or ng > 0) and Q and P_:
            q = max(Q, key=val); p = min(P_, key=val)
            if val(q) - val(p) <= 0: break
            aq, ap = a_(q), a_(p); nv -= (aq[0] - ap[0]); ng -= (aq[1] - ap[1])
            P_.remove(p); Q.remove(q); P_.append(q)
        return P_

    def _fix(hid, cur, book, outcome, acc, bear, cust):
        placed[hid] = (book, outcome)
        for d in (load_b, load_a, load_n, load_f, fixed_cnt): d.setdefault(book, 0)
        load_b[book] += bear; load_a[book] += acc; load_n[book] += 1; load_f[book] += cust
        if book == cur: fixed_cnt[book] += 1
        fav[book] = fav.get(book, 0) + al_v(hid, book); fag[book] = fag.get(book, 0) + al_g(hid, book)

    quebec = []
    for r in h.to_dict("records"):
        hid, cur, bear, acc = r["hierarchy_id"], r["book"], float(r["bear"]), int(r["accounts"])
        cust = int(bool(r["customer"]))
        g = (r["cell"] if VERT else (r["acct_geo"] if r["acct_geo"] in REGIONS else ""))
        meta[hid] = (cur, acc, float(r["bear_total"]), g, cust)
        if r.get("split_pin") and not r["hard"]: _fix(hid, cur, cur, "Retained (split from failing parent)", acc, bear, cust)
        elif r["hard"]: _fix(hid, cur, cur, "Hard lock (fixed)", acc, bear, cust)
        elif r["forced_sc"]: placed[hid] = ("", "Leaves segment (forced: segment or country)")
        elif not r["in_balance"]: _fix(hid, cur, cur, "Held in place (Quebec parent, not balanced)", acc, bear, cust)
        elif r["forced_quebec"]: quebec.append((hid, cur, bear, acc, r["acct_geo"], cust))
        elif VERT and r["no_vert"]: floaters.append(dict(hid=hid, cur=cur, bear=bear, acc=acc, cust=cust, g="", inc=False, nv=True, geo=(r["acct_geo"] if r["acct_geo"] in REGIONS else "")))   # Nov 11: no usable vertical is handled like no usable geography (a floater: kept to meet the retained floor, else placed to fill the largest gap)
        elif not g or g not in gbooks: floaters.append(dict(hid=hid, cur=cur, bear=bear, acc=acc, cust=cust, g="", inc=False, nv=False))
        else: units.append(dict(hid=hid, cur=cur, bear=bear, acc=acc, cust=cust, g=g, inc=False))
    for hid, cur, bear, acc, geo, cust in quebec:
        cands = [b for b in books if (qc_tok in b or b in qc_books) and BOOK_INDEX.get(b) == geo]
        if cands:
            b = min(cands, key=lambda x: load_b[x]); _fix(hid, cur, b, "Quebec placement", acc, bear, cust)
        else: placed[hid] = ("", "Not placed: no Quebec book in region")
    if inc is not None and len(inc):
        gk = "cell" if VERT else "region"
        for uid, s in inc.groupby("Account: Ult Parent ID"):
            g = s[gk].iloc[0]
            if g in gbooks:
                cu = int(bool(s.cust_any.any())) if "cust_any" in s.columns and P.get("customer_rule") == "any_account" else int(float(s.acv_hier_all.iloc[0]) > P["cust_threshold"])
                meta[uid] = ("", int(len(s)), float(s.bear.sum()), g, cu)
                units.append(dict(hid=uid, cur="", bear=float(s.bear.sum()), acc=int(len(s)), cust=cu, g=g, inc=True))

    _bkg = {b: KEY(b) for b in books}
    _tb = {G: (sum(load_b[b] for b in bl) + sum(u["bear"] for u in units if u["g"] == G)) / len(bl) for G, bl in gbooks.items()}
    head = {b: _tb[_bkg[b]] - load_b[b] for b in books}
    _cur_tot = {b: load_b[b] for b in books}
    for u in units:
        if u["cur"] in _cur_tot: _cur_tot[u["cur"]] += u["bear"]
    for b in books: RK_ST[b] = (_cur_tot[b] > _tb[_bkg[b]] * (1 + P["bear_band"]), _cur_tot[b] > _tb[_bkg[b]])   # (above band top, above target)
    # pins: a book keeps at least the retained floor. Families that belong to the book's own cell are kept first; any shortfall is met
    # by pinning the least-mismatched families sitting outside the cell (flagged "mismatch kept" in the output).
    al = {b: 0 for b in books}; mis = {b: [] for b in books}
    for u in units:
        c = u["cur"]
        if c in al: (al.__setitem__(c, al[c] + 1) if u["g"] == _bkg[c] else mis[c].append(u))
    _pin = set()
    for b in books:
        need = req[b] - fixed_cnt[b] - al[b]
        if need > 0 and mis[b]:
            k = min(need, len(mis[b]))
            for u in _pin_pick(b, mis[b], k, (head[b] / max(req[b] - fixed_cnt[b], 1))):
                _pin.add(u["hid"]); _fix(u["hid"], b, b, "Retained (outside its own geography or cell; pinned to meet the retained floor)", u["acc"], u["bear"], u["cust"]); cls[u["hid"]] = "Mismatch kept (retained floor)"
    fl_by = {}
    for f in floaters:
        if f["cur"] in al: fl_by.setdefault(f["cur"], []).append(f)
    for b in books:   # families with no usable geography that already sit in this book count toward its floor before anyone is sent away
        need = req[b] - fixed_cnt[b] - al[b]
        if need > 0 and fl_by.get(b):
            for u in _choose(fl_by[b], min(need, len(fl_by[b])), 0):
                _pin.add(u["hid"]); _fix(u["hid"], b, b, ("Retained (no usable vertical on the family; kept to meet the retained floor)" if u.get("nv") else "Retained (no usable geography on the account; kept to meet the retained floor)"), u["acc"], u["bear"], u["cust"]); cls[u["hid"]] = ("No usable vertical" if u.get("nv") else "No usable geography")
    floaters = [f for f in floaters if f["hid"] not in _pin]
    units = [u for u in units if u["hid"] not in _pin]

    MEGA = set(); SVk = {}; SGk = {}; MEM = {}; SB = {}; SF = {}; SA = {}; SN = {}; DEN = SN if FAM else SA; RET = {}; TBk = {}; TFk = {}; LO = {}; HI = {}; LF = {}; HF = {}
    def okret(b, newret): return newret >= req[b] or newret >= RET[b]
    diag = {}
    for G, bl in gbooks.items():
        mv = [u for u in units if u["g"] == G]
        allbl = list(bl); mega_here = []
        while True:   # a family bigger than a book's whole BEAR band cannot be balanced: it sits in one book, which is held aside from the cell's balance
            act = [b for b in allbl if b not in mega_here]
            if len(act) <= 1: break
            TB0 = (sum(load_b[b] for b in act) + sum(u["bear"] for u in mv)) / len(act)
            big = [u for u in mv if u["bear"] > TB0 * (1 + P["bear_band"])]
            if not big: break
            u = max(big, key=lambda x: x["bear"]); mv.remove(u); units.remove(u)
            dest = u["cur"] if u["cur"] in act else min(act, key=lambda x: (orig_n.get(x, 0) > 0, load_b[x]))
            _fix(u["hid"], u["cur"], dest, "Retained (stays in its book)" if u["cur"] == dest else ("Incoming (from outside the segment's books)" if u["inc"] else "Moved"), u["acc"], u["bear"], u["cust"])
            cls[u["hid"]] = "Mega family (held aside; flagged for audit)"; mega_here.append(dest); MEGA.add(dest)
        bl = [b for b in allbl if b not in mega_here]
        n = len(bl)
        _tb_books = allbl if P.get("mega_in_targets", True) else bl   # Nov 11 (Adam): a mega family and its book count in the cell's targets; they are still not a trade partner
        _tn = len(_tb_books)
        TB = (sum(load_b[b] for b in _tb_books) + sum(u["bear"] for u in mv)) / _tn
        TA = (sum(load_a[b] for b in _tb_books) + sum(u["acc"] for u in mv)) / _tn
        TF = (sum(load_f[b] for b in _tb_books) + sum(u["cust"] for u in mv)) / _tn
        lo_b, hi_b = TB * (1 - P["bear_band"]), TB * (1 + P["bear_band"]); lo_f, hi_f = TF * (1 - ep["fam_band"]), TF * (1 + ep["fam_band"])
        sb = {b: load_b[b] for b in bl}; sf = {b: load_f[b] for b in bl}; sa = {b: load_a[b] for b in bl}
        mem = {b: [] for b in bl}; ret = {b: fixed_cnt[b] for b in bl}
        for b in bl: RET[b] = ret[b]
        pool = []; bycur = {}
        for u in mv:
            if (not u["inc"]) and u["cur"] in mem: bycur.setdefault(u["cur"], []).append(u)
            else: pool.append(u)
        for b, us in bycur.items():
            k = min(len(us), max(0, req[b] - fixed_cnt[b])); sb0 = sb[b] + sum(u["bear"] for u in us); us2 = list(us)
            if ep.get("release_over_band") and sb0 > hi_b:   # release first (as Fullcast does): the largest unlocked families of an over-band book leave the stay candidates until the excess is covered, keeping at least k candidates
                shed = sb0 - hi_b
                for u in sorted(us, key=lambda x: -x["bear"]):
                    if shed <= 1e-9 or len(us2) - 1 < k: break
                    us2 = [x for x in us2 if x is not u]; shed -= u["bear"]
            kept = _rank(us2, k, head[b] / max(k, 1), RK, sb0 > hi_b, sb0 > TB, RNG); ids = {id(u) for u in kept}
            for u in us:
                if id(u) in ids: mem[b].append(u); sb[b] += u["bear"]; sf[b] += u["cust"]; sa[b] += u["acc"]; ret[b] += 1
                else: pool.append(u)
        for b in bl:   # 1) release from over-BEAR-band books, never below the retained floor
            while sb[b] > hi_b:
                cand = [u for u in mem[b] if u["cur"] == b]
                if not cand or ret[b] - 1 < req[b]: break
                shed = sb[b] - hi_b; big = [u for u in cand if u["bear"] >= shed]
                u = min(big, key=lambda x: x["bear"]) if big else max(cand, key=lambda x: x["bear"])
                mem[b].remove(u); sb[b] -= u["bear"]; sf[b] -= u["cust"]; sa[b] -= u["acc"]; ret[b] -= 1; pool.append(u)
        for u in sorted(pool, key=lambda x: (-x["bear"], -x["cust"], -x["acc"])):   # 2) place the pool, largest BEAR first
            def sc(b):
                nb, nf = sb[b] + u["bear"], sf[b] + u["cust"]
                viol = wb * (max(0, nb - hi_b) / TB if TB else 0) + wf * (max(0, nf - hi_f) / TF if TF else 0)
                return (round(viol, 6), 0 if b == u["cur"] else 1, wb * sb[b] / TB + (wf * sf[b] / TF if TF else 0) if TB else 0)
            b = min(bl, key=sc); mem[b].append(u); sb[b] += u["bear"]; sf[b] += u["cust"]; sa[b] += u["acc"]
            if u["cur"] == b: ret[b] += 1
        lam = ep["lam"]
        def dis(u, a, d): return 0 if u["inc"] else ((0 if d == u["cur"] else 1) - (0 if a == u["cur"] else 1))
        def ok_(b, nr): return nr >= req[b] or nr >= ret[b]
        it = 0
        for it in range(ep["max_iter"]):   # 3) improve: pair moves and swaps between the most over and most under books
            nm = {b: wb * (sb[b] / TB if TB else 0) + wf * (sf[b] / TF if TF else 0) for b in bl}
            order = sorted(bl, key=lambda x: -nm[x]); w = ep["pair_width"]; over, under = order[:w], order[::-1][:w]
            best = (-1e-12, None)
            for ia, a in enumerate(over):
                for idd, d in enumerate(under):
                    if a == d: continue
                    base = _f(sb[a], sf[a], TB, TF) + _f(sb[d], sf[d], TB, TF)
                    for u in mem[a]:
                        ra, rd = ret[a] - (u["cur"] == a), ret[d] + (u["cur"] == d)
                        if ok_(a, ra) and ok_(d, rd):
                            dl = _f(sb[a] - u["bear"], sf[a] - u["cust"], TB, TF) + _f(sb[d] + u["bear"], sf[d] + u["cust"], TB, TF) - base + lam * dis(u, a, d)
                            if dl < best[0]: best = (dl, ("m", u, a, d))
                    if ia >= 3 or idd >= 3: continue
                    su = sorted(mem[a], key=lambda x: -x["bear"]); sv = sorted(mem[d], key=lambda x: -x["bear"])
                    k = max(1, len(su) // ep["swap_sample"]); k2 = max(1, len(sv) // ep["swap_sample"])
                    for u in su[::k]:
                        for v in sv[::k2]:
                            ra = ret[a] - (u["cur"] == a) + (v["cur"] == a); rd = ret[d] + (u["cur"] == d) - (v["cur"] == d)
                            if not (ok_(a, ra) and ok_(d, rd)): continue
                            dl = (_f(sb[a] - u["bear"] + v["bear"], sf[a] - u["cust"] + v["cust"], TB, TF) + _f(sb[d] + u["bear"] - v["bear"], sf[d] + u["cust"] - v["cust"], TB, TF)
                                  - base + lam * (dis(u, a, d) + dis(v, d, a)))
                            if dl < best[0]: best = (dl, ("s", u, a, d, v))
            if best[1] is None: break
            mv_ = best[1]; u, a, d = mv_[1], mv_[2], mv_[3]
            mem[a].remove(u); mem[d].append(u); sb[a] -= u["bear"]; sf[a] -= u["cust"]; sa[a] -= u["acc"]; sb[d] += u["bear"]; sf[d] += u["cust"]; sa[d] += u["acc"]
            ret[a] -= (u["cur"] == a); ret[d] += (u["cur"] == d)
            if mv_[0] == "s":
                v = mv_[4]; mem[d].remove(v); mem[a].append(v); sb[d] -= v["bear"]; sf[d] -= v["cust"]; sa[d] -= v["acc"]; sb[a] += v["bear"]; sf[a] += v["cust"]; sa[a] += v["acc"]
                ret[d] -= (v["cur"] == d); ret[a] += (v["cur"] == a)
        diag[G] = dict(books=n, target_bear=TB, target_accounts=TA, target_customer_families=TF, iterations=it, movable=len(mv))
        for b in bl:
            MEM[b] = mem[b]; SB[b] = sb[b]; SF[b] = sf[b]; SA[b] = sa[b]; SN[b] = load_n[b] + len(mem[b]); RET[b] = ret[b]
            SVk[b] = fav.get(b, 0) + sum(al_v(u["hid"], b) for u in mem[b]); SGk[b] = fag.get(b, 0) + sum(al_g(u["hid"], b) for u in mem[b])
            TBk[b] = TB; TFk[b] = TF; LO[b] = lo_b; HI[b] = hi_b; LF[b] = lo_f; HF[b] = hi_f
        for b in mega_here:   # held aside: not a trade partner, kept out of the balance
            MEM[b] = []; SB[b] = load_b[b]; SF[b] = load_f[b]; SA[b] = load_a[b]; SN[b] = load_n[b]; RET[b] = fixed_cnt[b]; SVk[b] = fav.get(b, 0); SGk[b] = fag.get(b, 0)
            TBk[b] = TB; TFk[b] = TF; LO[b] = lo_b; HI[b] = hi_b; LF[b] = lo_f; HF[b] = hi_f

    # ---- Phase B: trades across cells, only for books still outside the BEAR band, lowest-priority attribute first ----
    def klass(u, d):
        uv, ur = parts(u["g"]); dv, dr = parts(KEY(d))
        if u["g"] == KEY(d): return "home"
        if ur == dr and uv != dv: return "vertical"
        if ur != dr and dr in adj.get(ur, set()): return "neighbor" if (uv == dv or uv is None) else "neighbor+vertical"
        return None
    stages = []
    if VERT and ep["trade_vertical"]: stages.append({"home", "vertical"})
    if ep["cross_region"]: stages.append({"home", "vertical", "neighbor"} if (VERT and ep["trade_vertical"]) else {"home", "neighbor"})
    if ep["cross_region"] and VERT and ep["trade_vertical"]: stages.append({"home", "vertical", "neighbor", "neighbor+vertical"})
    allb = [b for b in books if b in MEM and b not in MEGA]
    def bv(b, x): T = TBk[b]; return ((max(0, x - HI[b]) + max(0, LO[b] - x)) / T) if T else 0.0
    def fv(b, x): T = TFk[b]; return ((max(0, x - HF[b]) + max(0, LF[b] - x)) / T) if T else 0.0
    def _meets(nv, ng, nsa, dims):
        if nsa <= 0: return True
        return (("v" not in dims or gv is None or nv >= gv * nsa - 1e-9) and ("g" not in dims or gg is None or ng >= gg * nsa - 1e-9))
    def gate(u, a, d, kl):   # a vertical / neighbor trade needs both books at or above the goal of the dimension it changes, after the move
        if (gv is None and gg is None) or kl == "home": return True
        dims = {"vertical": "v", "neighbor": "g", "neighbor+vertical": "vg"}[kl]; h_ = u["hid"]
        return (_meets(SVk[a] - al_v(h_, a), SGk[a] - al_g(h_, a), DEN[a] - UW(u), dims) and _meets(SVk[d] + al_v(h_, d), SGk[d] + al_g(h_, d), DEN[d] + UW(u), dims))
    trades = 0
    for allowed in stages:
        for _ in range(ep["trade_iter"]):
            over = [b for b in allb if SB[b] > HI[b]]; under = [b for b in allb if SB[b] < LO[b]]
            if not over and not under: break
            best = (-1e-9, None)
            def consider(a, d):
                nonlocal best
                if a == d: return
                x_a = SB[a] - TBk[a]; x_d = TBk[d] - SB[d]
                want = min(x_a, x_d) if (x_a > 0 and x_d > 0) else max(x_a, x_d, 0)
                cand = sorted(MEM[a], key=lambda u: u["bear"]); keys = [u["bear"] for u in cand]
                if not cand: return
                i = bisect.bisect_left(keys, want)
                for j in range(max(0, i - 3), min(len(cand), i + 3)):
                    u = cand[j]; kl = klass(u, d)
                    if kl is None or kl not in allowed: continue
                    ra, rd = RET[a] - (u["cur"] == a), RET[d] + (u["cur"] == d)
                    if not (okret(a, ra) and okret(d, rd)): continue
                    nb_a, nb_d = SB[a] - u["bear"], SB[d] + u["bear"]
                    dbear = bv(a, nb_a) + bv(d, nb_d) - bv(a, SB[a]) - bv(d, SB[d])
                    if dbear > -1e-6: continue
                    dfam = fv(a, SF[a] - u["cust"]) + fv(d, SF[d] + u["cust"]) - fv(a, SF[a]) - fv(d, SF[d])
                    dl = wb * dbear + wf * dfam + ep["lam"] * (0 if u["inc"] else ((0 if d == u["cur"] else 1) - (0 if a == u["cur"] else 1)))
                    if dl < best[0]:
                        if not gate(u, a, d, kl): held.update(x for x in (a, d) if SB[x] > HI[x] or SB[x] < LO[x]); continue
                        best = (dl, (u, a, d))
            for a in over:
                ra_ = parts(KEY(a))[1]; ok_regs = {ra_} | adj.get(ra_, set())
                for d in sorted((x for x in allb if parts(KEY(x))[1] in ok_regs and x != a), key=lambda x: SB[x] / TBk[x] if TBk[x] else 0)[:25]: consider(a, d)
            for d in under:
                rd_ = parts(KEY(d))[1]; ok_regs = {rd_} | adj.get(rd_, set())
                for a in sorted((x for x in allb if parts(KEY(x))[1] in ok_regs and x != d), key=lambda x: -(SB[x] / TBk[x]) if TBk[x] else 0)[:25]: consider(a, d)
            if best[1] is None: break
            u, a, d = best[1]
            MEM[a].remove(u); MEM[d].append(u); SB[a] -= u["bear"]; SB[d] += u["bear"]; SF[a] -= u["cust"]; SF[d] += u["cust"]; SA[a] -= u["acc"]; SA[d] += u["acc"]; SN[a] -= 1; SN[d] += 1
            RET[a] -= (u["cur"] == a); RET[d] += (u["cur"] == d); SVk[a] -= al_v(u["hid"], a); SVk[d] += al_v(u["hid"], d); SGk[a] -= al_g(u["hid"], a); SGk[d] += al_g(u["hid"], d); trades += 1
    for b in allb:
        for u in MEM[b]:
            placed[u["hid"]] = (b, "Retained (stays in its book)" if u["cur"] == b else ("Incoming (from outside the segment's books)" if u["inc"] else "Moved"))
            k = klass(u, b)
            cls[u["hid"]] = {"home": "Home cell", "vertical": "Other vertical, same region", "neighbor": "Neighbor region, same vertical", "neighbor+vertical": "Neighbor region, other vertical", None: "Mismatch kept (retained floor)"}[k]
            load_b[b], load_a[b], load_f[b] = SB[b], SA[b], SF[b]; load_n[b] = SN[b]
    gal = {b: SGk.get(b, 0) for b in books}   # running geo-aligned account count per book
    for u in sorted(floaters, key=lambda x: (-x["bear"], -x["cust"])):   # no usable geography or cell: to the book furthest below target
        def gap(b):
            t = diag.get(KEY(b), {}); TB, TF = t.get("target_bear", 0), t.get("target_customer_families", 0)
            return wb * ((TB - load_b[b]) / TB if TB else 0) + wf * ((TF - load_f[b]) / TF if TF else 0)
        ok_ = [x for x in books if KEY(x) in diag]
        if u.get("nv") and u.get("geo"):   # no usable vertical but a known geography: geo alignment first, then contiguous regions
            _r = {u["geo"]} | adj.get(u["geo"], set()); _all = [x for x in ok_ if parts(KEY(x))[1] in _r]
            if _all:
                _own = [x for x in _all if parts(KEY(x))[1] == u["geo"]]
                _bel = [x for x in _own if gg is not None and gal[x] < gg * LD[x] - 1e-9]   # own-region books still below the geo alignment goal come first
                if _bel: ok_ = _bel
                else:   # own-region books are at goal: contiguous books are open, provided they stay at or above the goal after receiving the family
                    _adj = [x for x in _all if x not in _own and (gg is None or gal[x] >= gg * (LD[x] + UW(u)) - 1e-9)]
                    ok_ = _own + _adj if (_own + _adj) else _all
        b = max(ok_, key=gap)
        load_b[b] += u["bear"]; load_a[b] += u["acc"]; load_n[b] += 1; load_f[b] += u["cust"]; gal[b] += al_g(u["hid"], b)
        placed[u["hid"]] = (b, "Placed to fill the largest gap (no usable vertical on the family)" if u.get("nv") else "Placed to fill the largest gap (no usable geography on the account)"); cls[u["hid"]] = ("No usable vertical" if u.get("nv") else "No usable geography")
    pl = pd.DataFrame([dict(hierarchy_id=k, current_book=meta[k][0], proposed_book=v[0], outcome=v[1], accounts=meta[k][1], hierarchy_bear=meta[k][2], customer=meta[k][4],
                            balance_group=meta[k][3], placement_class=cls.get(k, "")) for k, v in placed.items()])
    fin_v = {b: 0 for b in books}; fin_g = {b: 0 for b in books}; fin_vf = {b: 0 for b in books}; fin_gf = {b: 0 for b in books}; fin_bf = {b: 0 for b in books}
    for hid_, (b_, _o) in placed.items():
        if b_ in fin_v:
            fin_v[b_] += _av(hid_, b_); fin_g[b_] += _ag(hid_, b_)
            _vf, _gf = (1 if _avp(hid_, b_) > 0 else 0), _agf(hid_, b_)   # aggregated family: the family counts once, on its ultimate parent's vertical and geography
            fin_vf[b_] += _vf; fin_gf[b_] += _gf; fin_bf[b_] += (_vf and _gf)
    summ = []
    for b in books:
        s = pl[pl.proposed_book == b]
        cur = h[h.book == b]
        tg = diag.get(KEY(b), {})
        TB, TA, TF = tg.get("target_bear", float("nan")), tg.get("target_accounts", float("nan")), tg.get("target_customer_families", float("nan"))
        lo, hi = TB * (1 - P["bear_band"]), TB * (1 + P["bear_band"])
        flo, fhi = TF * (1 - ep["fam_band"]), TF * (1 + ep["fam_band"])
        alo, ahi = TA * (1 - ep["count_band"]), TA * (1 + ep["count_band"])
        bear_in, acc_in, fam_in = float(s.hierarchy_bear.sum()), int(s.accounts.sum()), int(s.customer.sum())
        stay = int(s.outcome.str.startswith(("Hard", "Retained", "Held")).sum()) if len(s) else 0
        stay_cur = int(((s.current_book == b)).sum()) if len(s) else 0
        nhard = int((s.outcome == "Hard lock (fixed)").sum()); bear_ok = bool(lo <= bear_in <= hi); n_cur = len(cur)
        left = n_cur - stay_cur
        _fm = ep["align_basis"] == "families"; _den = (len(s) if _fm else acc_in); _fv, _fg = ((fin_vf[b], fin_gf[b]) if _fm else (fin_v[b], fin_g[b]))
        _gv, _gg = gv, gg   # effective goals of the chosen basis
        vgm = (bool(_fv >= _gv * _den - 1e-9) if (_gv is not None and _den) else None); ggm = (bool(_fg >= _gg * _den - 1e-9) if (_gg is not None and _den) else None)
        summ.append(dict(book=b, balance_group=KEY(b), fy27_hierarchies=n_cur, proposed_hierarchies=len(s), proposed_accounts=acc_in, target_accounts=TA,
                         accounts_band_low=alo, accounts_band_high=ahi, accounts_in_band=bool(alo <= acc_in <= ahi),
                         proposed_bear=bear_in, target_bear=TB, bear_band_low=lo, bear_band_high=hi, bear_in_band=bear_ok,
                         bear_vs_target=(bear_in / TB - 1 if TB else float("nan")),
                         proposed_customer_families=fam_in, target_customer_families=TF, customer_families_band_low=flo, customer_families_band_high=fhi,
                         customer_families_in_band=bool(flo <= fam_in <= fhi) if TF == TF else False,
                         customer_families_vs_target=(fam_in / TF - 1 if TF else float("nan")),
                         leftout_hierarchies=int(s.placement_class.isin(["No usable vertical", "No usable geography"]).sum()), leftout_accounts=int(s.accounts[s.placement_class.isin(["No usable vertical", "No usable geography"])].sum()),
                         leftout_bear=float(s.hierarchy_bear[s.placement_class.isin(["No usable vertical", "No usable geography"])].sum()), leftout_customer_families=int(s.customer[s.placement_class.isin(["No usable vertical", "No usable geography"])].sum()),
                         hard_locked=nhard, stays=stay_cur, moved_in=int(len(s) - stay_cur), moved_out=int(left),
                         retained_pct=(stay_cur / n_cur if n_cur else float("nan")), retained_required=req[b],
                         retained_ok=bool(n_cur == 0 or stay_cur >= req[b]),
                         disruption_pct=(left / n_cur if n_cur else float("nan")), disruption_cap=cap, within_disruption_cap=bool(n_cur == 0 or left / n_cur <= cap + 1e-9),
                         constrained=bool((not bear_ok) and (nhard > 0 or (n_cur and stay_cur <= req[b]))),
                         mega_family_book=bool(b in MEGA),
                         mismatch_kept=int(s.placement_class.str.startswith("Mismatch").sum()),
                         other_vertical=int((s.placement_class == "Other vertical, same region").sum()),
                         neighbor_region=int(s.placement_class.str.startswith("Neighbor").sum()),
                         vertical_aligned_pct=(fin_v[b] / acc_in if (VERT and acc_in) else float("nan")), geo_aligned_pct=(fin_g[b] / acc_in if acc_in else float("nan")),
                         vertical_aligned_fam_pct=(fin_vf[b] / len(s) if (VERT and len(s)) else float("nan")), geo_aligned_fam_pct=(fin_gf[b] / len(s) if len(s) else float("nan")), geo_vert_aligned_fam_pct=(fin_bf[b] / len(s) if (VERT and len(s)) else float("nan")), align_basis=ep["align_basis"],
                         vertical_goal=(_gv if _gv is not None else float("nan")), geo_goal=(_gg if _gg is not None else float("nan")),
                         vertical_goal_met=vgm, geo_goal_met=ggm,
                         alignment_flag=("Goal not reachable under cap" if (vgm is False or ggm is False) else ""),
                         bear_held_by_alignment_goal=bool(b in held and not bear_ok)))
    diag["_trades"] = trades; diag["_align"] = dict(vert_goal=gv, geo_goal=gg, books_where_goal_blocked_a_trade=len(held), pin_swap_books=len(pin_need or {}))
    return pl, pd.DataFrame(summ), diag, ep


def run(h, inc, BOOK_INDEX, KEY, VERT, REGIONS, P, ep=None, AGEO=None):
    """Pass 1 pins by BEAR spacing (run4 behavior). With alignment goals on, books still below goal get their pins swapped toward more aligned families
    (only as many swaps as the shortfall needs) and the engine re-runs, up to 3 more passes; the pass with the fewest books below goal is kept."""
    args = (h, inc, BOOK_INDEX, KEY, VERT, REGIONS, P, ep, AGEO)
    res = _run(*args); _fm0 = res[3]["align_basis"] == "families"; gv, gg = ((res[3]["vert_align_goal_fam"], res[3]["geo_align_goal_fam"]) if _fm0 else (res[3]["vert_align_goal"], res[3]["geo_align_goal"]))
    if (gv is None and gg is None) or not res[3].get("pin_repair"): return res   # pin repair is off by default (Nov 10: limited upside, noisy); set pin_repair=true in priorities to try it
    def short(es):
        out = {}
        for r in es[es.proposed_accounts > 0].itertuples():
            nv = (max(0, math.ceil(gv * r.proposed_hierarchies - r.vertical_aligned_fam_pct * r.proposed_hierarchies - 1e-6)) if _fm0 else max(0, math.ceil(gv * r.proposed_accounts - r.vertical_aligned_pct * r.proposed_accounts - 1e-6))) if gv is not None else 0
            ng = (max(0, math.ceil(gg * r.proposed_hierarchies - r.geo_aligned_fam_pct * r.proposed_hierarchies - 1e-6)) if _fm0 else max(0, math.ceil(gg * r.proposed_accounts - r.geo_aligned_pct * r.proposed_accounts - 1e-6))) if gg is not None else 0
            if nv or ng: out[r.book] = (nv, ng)
        return out
    def score(r): return (len(short(r[1])), int((~r[1].bear_in_band & (r[1].proposed_accounts > 0)).sum()))
    best, cur, need = res, res, {}
    best[2]["_align"]["pin_passes"] = 1
    for it in range(3):
        sh = short(cur[1])
        if not sh: break
        for b, (nv, ng) in sh.items(): o = need.get(b, (0, 0)); need[b] = (o[0] + nv, o[1] + ng)
        nxt = _run(*args, pin_need=dict(need)); nxt[2]["_align"]["pin_passes"] = it + 2
        if score(nxt) < score(best): best = nxt
        cur = nxt
    return best
