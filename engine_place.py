"""Engine placement method (added Nov 3). Places every in-scope hierarchy into a book itself, with no Fullcast step.
Order: scope (done by build_carve) -> hard locks fixed -> cells -> constrained assignment per balance group
(geography, or vertical x geography for MM US). Soft locks are NOT an input here: the hierarchies that stay in their
current book are reported as an output ("Retained"). Pure python; reads the frames build_carve already built.
Default method in build_carve stays "fullcast"; this module only runs with --method engine."""
import math
import pandas as pd

DEFAULTS = dict(count_band=0.10, lam=0.02, max_iter=3000, swap_sample=40, pair_width=8)
# count_band: tolerance on accounts per book (Adam: equal accounts per book; tolerance is a setting, subject to change)
# lam: price of moving a hierarchy out of its current book, in units of squared relative deviation (disruption tiebreak)


def _choose(us, k, avg):
    """Pick k hierarchies to retain. If the book has little room (target average per retained hierarchy is below the median BEAR),
    keep the smallest; otherwise spread evenly across the BEAR range (today's stratified behaviour)."""
    us = sorted(us, key=lambda x: x["bear"]); n = len(us)
    if k <= 0 or n == 0: return []
    if k >= n: return us
    med = us[n // 2]["bear"]
    if avg < med: return us[:k]
    return [us[int((i + 0.5) * n / k)] for i in range(k)]


def _f(b, a, T, A):
    return ((b / T - 1.0) ** 2 if T > 0 else 0.0) + ((a / A - 1.0) ** 2 if A > 0 else 0.0)


def run(h, inc, BOOK_INDEX, KEY, VERT, REGIONS, P, ep=None):
    ep = {**DEFAULTS, **(ep or {})}
    books = list(BOOK_INDEX)
    gbooks = {}
    for b in books: gbooks.setdefault(KEY(b), []).append(b)
    qc_tok = P.get("quebec_book_token", "_QC_")
    orig_n = h.groupby("book").size().to_dict()
    req = {b: math.ceil(P["retained_target"] * orig_n.get(b, 0) - 1e-9) for b in books}
    load_b = {b: 0.0 for b in books}; load_a = {b: 0 for b in books}; fixed_cnt = {b: 0 for b in books}
    placed = {}          # hid -> (book, outcome)
    meta = {}            # hid -> (cur, accounts, bear, group)
    units = []; floaters = []

    def _fix(hid, cur, book, outcome, acc, bear):
        placed[hid] = (book, outcome)
        load_b.setdefault(book, 0.0); load_a.setdefault(book, 0); fixed_cnt.setdefault(book, 0)
        load_b[book] += bear; load_a[book] += acc
        if book == cur: fixed_cnt[book] += 1

    quebec = []
    for r in h.to_dict("records"):
        hid, cur, bear, acc = r["hierarchy_id"], r["book"], float(r["bear"]), int(r["accounts"])
        g = (r["cell"] if VERT else (r["acct_geo"] if r["acct_geo"] in REGIONS else ""))
        meta[hid] = (cur, acc, float(r["bear_total"]), g)
        if r["hard"]: _fix(hid, cur, cur, "Hard lock (fixed)", acc, bear)
        elif r["forced_sc"]: placed[hid] = ("", "Leaves segment (forced: segment or country)")
        elif not r["in_balance"]: _fix(hid, cur, cur, "Held in place (Quebec parent, not balanced)", acc, bear)
        elif r["forced_quebec"]: quebec.append((hid, cur, bear, acc, r["acct_geo"]))
        elif VERT and r["no_vert"]: placed[hid] = ("", "Left out (no vertical)")
        elif not g or g not in gbooks: floaters.append(dict(hid=hid, cur=cur, bear=bear, acc=acc, g="", inc=False))   # no usable geography/cell: placed by largest gap after the groups
        else: units.append(dict(hid=hid, cur=cur, bear=bear, acc=acc, g=g, inc=False))
    for hid, cur, bear, acc, geo in quebec:   # Quebec rule: child in Quebec, parent elsewhere -> a Quebec book in the region (least BEAR)
        cands = [b for b in books if qc_tok in b and BOOK_INDEX.get(b) == geo]
        if cands:
            b = min(cands, key=lambda x: load_b[x]); _fix(hid, cur, b, "Quebec placement", acc, bear)
        else: placed[hid] = ("", "Not placed: no Quebec book in region")
    if inc is not None and len(inc):
        gk = "cell" if VERT else "region"
        for uid, s in inc.groupby("Account: Ult Parent ID"):
            g = s[gk].iloc[0]
            if g in gbooks:
                meta[uid] = ("", int(len(s)), float(s.bear.sum()), g)
                units.append(dict(hid=uid, cur="", bear=float(s.bear.sum()), acc=int(len(s)), g=g, inc=True))

    # provisional headroom per book (target if everything were movable, minus what is already fixed in the book)
    _bkg = {b: KEY(b) for b in books}
    _tb = {G: (sum(load_b[b] for b in bl) + sum(u["bear"] for u in units if u["g"] == G)) / len(bl) for G, bl in gbooks.items()}
    head = {b: _tb[_bkg[b]] - load_b[b] for b in books}
    # pins: a book keeps at least the retained floor (same rule as today). If too few of its hierarchies belong to the book's own
    # geography/cell, the shortfall is met by pinning hierarchies that sit outside it.
    al = {b: 0 for b in books}; mis = {b: [] for b in books}
    for u in units:
        c = u["cur"]
        if c in al: (al.__setitem__(c, al[c] + 1) if u["g"] == _bkg[c] else mis[c].append(u))
    _pin = set()
    for b in books:
        need = req[b] - fixed_cnt[b] - al[b]
        if need > 0 and mis[b]:
            k = min(need, len(mis[b]))
            for u in _choose(mis[b], k, (head[b] / max(req[b] - fixed_cnt[b], 1))):
                _pin.add(u["hid"]); _fix(u["hid"], b, b, "Retained (outside its own geography or cell; pinned to meet the retained floor)", u["acc"], u["bear"])
    units = [u for u in units if u["hid"] not in _pin]

    diag = {}
    for G, bl in gbooks.items():
        mv = [u for u in units if u["g"] == G]
        TB = (sum(load_b[b] for b in bl) + sum(u["bear"] for u in mv)) / len(bl)
        TA = (sum(load_a[b] for b in bl) + sum(u["acc"] for u in mv)) / len(bl)
        hi_b, hi_a = TB * (1 + P["bear_band"]), TA * (1 + ep["count_band"])
        sb = {b: load_b[b] for b in bl}; sa = {b: load_a[b] for b in bl}
        mem = {b: [] for b in bl}; ret = {b: fixed_cnt[b] for b in bl}
        pool = []
        bycur = {}
        for u in mv:
            if (not u["inc"]) and u["cur"] in mem: bycur.setdefault(u["cur"], []).append(u)
            else: pool.append(u)
        for b, us in bycur.items():   # retain exactly what the floor needs, spread across the BEAR range; the rest are free to move (or return)
            k = min(len(us), max(0, req[b] - fixed_cnt[b])); kept = _choose(us, k, head[b] / max(k, 1)); ids = {id(u) for u in kept}
            for u in us:
                if id(u) in ids: mem[b].append(u); sb[b] += u["bear"]; sa[b] += u["acc"]; ret[b] += 1
                else: pool.append(u)
        # 1) release from over-band books (smallest hierarchy that covers the overage, else largest), never below the retained floor
        for b in bl:
            while (sb[b] > hi_b or sa[b] > hi_a):
                cand = [u for u in mem[b] if u["cur"] == b]
                if not cand or ret[b] - 1 < req[b]: break
                if sb[b] > hi_b:
                    shed = sb[b] - hi_b; big = [u for u in cand if u["bear"] >= shed]
                    u = min(big, key=lambda x: x["bear"]) if big else max(cand, key=lambda x: x["bear"])
                else:
                    shed = sa[b] - hi_a; big = [u for u in cand if u["acc"] >= shed]
                    u = min(big, key=lambda x: x["acc"]) if big else max(cand, key=lambda x: x["acc"])
                mem[b].remove(u); sb[b] -= u["bear"]; sa[b] -= u["acc"]; ret[b] -= 1; pool.append(u)
        # 2) place the pool, largest BEAR first, into the book with room (least violation, then lowest load)
        for u in sorted(pool, key=lambda x: (-x["bear"], -x["acc"])):
            def sc(b):
                nb, na = sb[b] + u["bear"], sa[b] + u["acc"]
                viol = (max(0, nb - hi_b) / TB if TB else 0) + (max(0, na - hi_a) / TA if TA else 0)
                return (round(viol, 6), 0 if b == u["cur"] else 1, sb[b] / TB + sa[b] / TA if TB and TA else 0)
            b = min(bl, key=sc); mem[b].append(u); sb[b] += u["bear"]; sa[b] += u["acc"]
            if u["cur"] == b: ret[b] += 1
        # 3) improve: pair moves and swaps between the most over and most under books
        lam = ep["lam"]
        def dis(u, a, d): return 0 if u["inc"] else ((0 if d == u["cur"] else 1) - (0 if a == u["cur"] else 1))
        def okret(b, newret): return newret >= req[b] or newret >= ret[b]
        it = 0
        for it in range(ep["max_iter"]):
            nm = {b: (sb[b] / TB if TB else 0) + (sa[b] / TA if TA else 0) for b in bl}
            order = sorted(bl, key=lambda x: -nm[x]); w = ep["pair_width"]; over, under = order[:w], order[::-1][:w]
            best = (-1e-12, None)
            for ia, a in enumerate(over):
                for idd, d in enumerate(under):
                    if a == d: continue
                    base = _f(sb[a], sa[a], TB, TA) + _f(sb[d], sa[d], TB, TA)
                    for u in mem[a]:
                        ra, rd = ret[a] - (u["cur"] == a), ret[d] + (u["cur"] == d)
                        if okret(a, ra) and okret(d, rd):
                            dl = _f(sb[a] - u["bear"], sa[a] - u["acc"], TB, TA) + _f(sb[d] + u["bear"], sa[d] + u["acc"], TB, TA) - base + lam * dis(u, a, d)
                            if dl < best[0]: best = (dl, ("m", u, a, d))
                    if ia >= 3 or idd >= 3: continue   # swaps only for the most extreme pairs (speed)
                    su = sorted(mem[a], key=lambda x: -x["bear"]); sv = sorted(mem[d], key=lambda x: -x["bear"])
                    k = max(1, len(su) // ep["swap_sample"]); k2 = max(1, len(sv) // ep["swap_sample"])
                    for u in su[::k]:
                        for v in sv[::k2]:
                            ra = ret[a] - (u["cur"] == a) + (v["cur"] == a); rd = ret[d] + (u["cur"] == d) - (v["cur"] == d)
                            if not (okret(a, ra) and okret(d, rd)): continue
                            dl = (_f(sb[a] - u["bear"] + v["bear"], sa[a] - u["acc"] + v["acc"], TB, TA) + _f(sb[d] + u["bear"] - v["bear"], sa[d] + u["acc"] - v["acc"], TB, TA)
                                  - base + lam * (dis(u, a, d) + dis(v, d, a)))
                            if dl < best[0]: best = (dl, ("s", u, a, d, v))
            if best[1] is None: break
            mv_ = best[1]; u, a, d = mv_[1], mv_[2], mv_[3]
            mem[a].remove(u); mem[d].append(u); sb[a] -= u["bear"]; sa[a] -= u["acc"]; sb[d] += u["bear"]; sa[d] += u["acc"]
            ret[a] -= (u["cur"] == a); ret[d] += (u["cur"] == d)
            if mv_[0] == "s":
                v = mv_[4]; mem[d].remove(v); mem[a].append(v); sb[d] -= v["bear"]; sa[d] -= v["acc"]; sb[a] += v["bear"]; sa[a] += v["acc"]
                ret[d] -= (v["cur"] == d); ret[a] += (v["cur"] == a)
        diag[G] = dict(books=len(bl), target_bear=TB, target_accounts=TA, iterations=it, movable=len(mv))
        for b in bl:
            for u in mem[b]:
                placed[u["hid"]] = (b, "Retained (stays in its book)" if u["cur"] == b else ("Incoming (from outside the segment's books)" if u["inc"] else "Moved"))
                load_b[b] = load_b.get(b, 0.0); 
        for b in bl: load_b[b], load_a[b] = sb[b], sa[b]
    # floaters: hierarchies with no usable geography or cell go to whichever book is furthest below its target (normalized BEAR + accounts gap)
    for u in sorted(floaters, key=lambda x: (-x["bear"], -x["acc"])):
        def gap(b):
            t = diag.get(KEY(b), {}); TB, TA = t.get("target_bear", 0), t.get("target_accounts", 0)
            return ((TB - load_b[b]) / TB if TB else 0) + ((TA - load_a[b]) / TA if TA else 0)
        b = max((x for x in books if KEY(x) in diag), key=gap)
        load_b[b] += u["bear"]; load_a[b] += u["acc"]
        placed[u["hid"]] = (b, "Placed to fill the largest gap (no usable geography on the account)")
    # tables
    pl = pd.DataFrame([dict(hierarchy_id=k, current_book=meta[k][0], proposed_book=v[0], outcome=v[1], accounts=meta[k][1], hierarchy_bear=meta[k][2], balance_group=meta[k][3]) for k, v in placed.items()])
    summ = []
    for b in books:
        s = pl[pl.proposed_book == b]
        cur = h[h.book == b]
        tg = diag.get(KEY(b), {})
        TB, TA = tg.get("target_bear", float("nan")), tg.get("target_accounts", float("nan"))
        lo, hi = TB * (1 - P["bear_band"]), TB * (1 + P["bear_band"])
        alo, ahi = TA * (1 - ep["count_band"]), TA * (1 + ep["count_band"])
        bear_in, acc_in = float(s.hierarchy_bear.sum()), int(s.accounts.sum())
        stay = int(s.outcome.str.startswith(("Hard", "Retained", "Held")).sum() - 0) if len(s) else 0
        stay_cur = int(((s.current_book == b)).sum()) if len(s) else 0
        summ.append(dict(book=b, balance_group=KEY(b), fy27_hierarchies=len(cur), proposed_hierarchies=len(s), proposed_accounts=acc_in, target_accounts=TA,
                         accounts_band_low=alo, accounts_band_high=ahi, accounts_in_band=bool(alo <= acc_in <= ahi),
                         proposed_bear=bear_in, target_bear=TB, bear_band_low=lo, bear_band_high=hi, bear_in_band=bool(lo <= bear_in <= hi),
                         bear_vs_target=(bear_in / TB - 1 if TB else float("nan")),
                         hard_locked=int((s.outcome == "Hard lock (fixed)").sum()), stays=stay_cur,
                         moved_in=int(len(s) - stay_cur), moved_out=int(len(cur) - stay_cur),
                         retained_pct=(stay_cur / len(cur) if len(cur) else float("nan")), retained_required=req[b],
                         retained_ok=bool(len(cur) == 0 or stay_cur >= req[b])))
    return pl, pd.DataFrame(summ), diag, ep
