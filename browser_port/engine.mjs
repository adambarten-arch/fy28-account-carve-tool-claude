// JavaScript port of engine_place.py (engine method v2). Line-by-line translation; Python semantics noted where they matter.
import { pySum, npSum, pyRound } from './pyrt.mjs';

const DEFAULTS = { w_bear: 3.0, w_fam: 1.0, fam_band: 0.10, count_band: 0.10, lam: 0.02, max_iter: 3000, swap_sample: 40, pair_width: 8,
  cross_region: true, trade_vertical: true, trade_iter: 600, adjacency: {}, vert_align_goal: null, geo_align_goal: null, pin_repair: false,
  ranking: 'smallest_over_band', release_over_band: false, rank_seed: 7, align_basis: 'families', vert_align_goal_fam: null, geo_align_goal_fam: null };
const RANKINGS = ['stratified', 'smallest_over_band', 'target_seeking', 'highest_first', 'random'];
const sortBy = (us, f) => us.map((u, i) => [f(u), i, u]).sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] - b[1])).map((x) => x[2]);
const cmpTuple = (a, b) => { for (let i = 0; i < a.length; i++) { if (a[i] < b[i]) return -1; if (a[i] > b[i]) return 1; } return 0; };
const minBy = (arr, f) => { let best = null, bk = null; for (const x of arr) { const k = f(x); if (bk === null || (Array.isArray(k) ? cmpTuple(k, bk) < 0 : k < bk)) { best = x; bk = k; } } return best; };
const maxBy = (arr, f) => { let best = null, bk = null; for (const x of arr) { const k = f(x); if (bk === null || k > bk) { best = x; bk = k; } } return best; };
const T = (b) => (b ? 1 : 0);
const sortTuple = (arr, f) => arr.map((x, i) => [f(x), i, x]).sort((p, q) => cmpTuple(p[0], q[0]) || p[1] - q[1]).map((x) => x[2]);

function choose(us0, k, avg) {
  const us = sortBy(us0, (x) => x.bear); const n = us.length;
  if (k <= 0 || n === 0) return []; if (k >= n) return us;
  const med = us[Math.floor(n / 2)].bear; if (avg < med) return us.slice(0, k);
  const out = []; for (let i = 0; i < k; i++) out.push(us[Math.trunc(((i + 0.5) * n) / k)]); return out;
}
function rank(us, k, avg, mode, overBand, overTgt) {
  const n = us.length; if (k <= 0 || n === 0) return []; if (k >= n) return us;
  if (mode === 'smallest_over_band' && overBand) return sortBy(us, (x) => x.bear).slice(0, k);
  if (mode === 'target_seeking') { const s = sortBy(us, (x) => x.bear); return overTgt ? s.slice(0, k) : s.reverse().slice(0, k); }
  if (mode === 'highest_first') return sortBy(us, (x) => -x.bear).slice(0, k);
  if (mode === 'random') throw new Error('ranking=random is not supported in the browser version');
  return choose(us, k, avg);
}
const upd = (m, k, v) => m.set(k, v);

export function runEngine(h, inc, BOOK_INDEX, KEY, VERT, REGIONS, P, ep0, AGEO, AVERT) {
  const ep = { ...DEFAULTS, ...(ep0 || {}) };
  if (ep.pin_repair) throw new Error('pin_repair is not supported in the browser version');
  const RK = ep.ranking || 'smallest_over_band'; if (!RANKINGS.includes(RK)) throw new Error('bad ranking ' + RK);
  const RK_ST = {};
  const _g = (x) => { if (x === null || x === undefined || x === '') return null; x = parseFloat(x); return x > 1 ? x / 100.0 : x; };
  let gv = VERT ? _g(ep.vert_align_goal) : null; let gg = _g(ep.geo_align_goal);
  ep.geo_align_assumed = false; ep.vert_align_goal = gv; ep.geo_align_goal = gg;
  ep.vert_align_goal_fam = VERT ? _g(ep.vert_align_goal_fam) : null; ep.geo_align_goal_fam = _g(ep.geo_align_goal_fam);
  ep.align_basis = String(ep.align_basis ?? 'families').toLowerCase().startsWith('fam') ? 'families' : 'accounts';
  const FAM = ep.align_basis === 'families';
  if (FAM) { gv = ep.vert_align_goal_fam; gg = ep.geo_align_goal_fam; }
  const wb = parseFloat(ep.w_bear), wf = parseFloat(ep.w_fam);
  const _f = (b, f, T_, F) => wb * (T_ > 0 ? (b / T_ - 1.0) ** 2 : 0.0) + wf * (F > 0 ? (f / F - 1.0) ** 2 : 0.0);
  const adj = {}; for (const [r, v] of Object.entries(ep.adjacency)) adj[r] = new Set(v);
  for (const [r, v] of Object.entries(adj)) for (const x of [...v]) { if (!adj[x]) adj[x] = new Set(); adj[x].add(r); }
  const adjGet = (r) => adj[r] || new Set();
  const parts = (g) => (VERT && g.includes('|') ? g.split('|') : [null, g]);
  const books = Object.keys(BOOK_INDEX); const gbooks = new Map();
  for (const b of books) { const k = KEY(b); if (!gbooks.has(k)) gbooks.set(k, []); gbooks.get(k).push(b); }
  const qcTok = P.quebec_book_token || '_QC_'; const qcBooks = new Set(P.quebec_books || []);
  const origN = {}; for (const r of h) origN[r.book] = (origN[r.book] || 0) + 1;
  const cap = parseFloat(P.disruption_cap !== undefined ? P.disruption_cap : 1 - (P.retained_target ?? 0.5));
  const req = {}; for (const b of books) req[b] = Math.ceil((1 - cap) * (origN[b] || 0) - 1e-9);
  const z = () => Object.fromEntries(books.map((b) => [b, 0]));
  const load_b = z(), load_a = z(), load_n = z(), load_f = z(), fixed_cnt = z(); const LD = FAM ? load_n : load_a;
  const placed = new Map(), meta = new Map(), cls = new Map(); let units = [], floaters = [];
  // alignment helpers
  const vert_of = new Map(); if (VERT) for (const r of h) vert_of.set(r.hierarchy_id, r.vertical);
  const geo_of = new Map(); if (AGEO) for (const [k, v] of Object.entries(AGEO)) geo_of.set(k, { ...v });
  for (const r of h) if (!geo_of.has(r.hierarchy_id)) geo_of.set(r.hierarchy_id, { [r.acct_geo]: r.accounts });
  const incBy = new Map(); if (inc && inc.length) for (const x of inc) { if (!incBy.has(x.uid)) incBy.set(x.uid, []); incBy.get(x.uid).push(x); }
  const incUids = [...incBy.keys()].sort();
  const vcount = (arr) => { const c = new Map(); for (const v of arr) c.set(v, (c.get(v) || 0) + 1); return [...c.entries()].sort((a, b) => b[1] - a[1]); };  // stable: ties keep first-appearance order
  if (inc && inc.length) {
    if (VERT) for (const u of incUids) vert_of.set(u, incBy.get(u)[0].vertical);
    for (const u of incUids) geo_of.set(u, Object.fromEntries(vcount(incBy.get(u).map((x) => x.region))));
  }
  const _pc = {}; const _bp = (b) => (_pc[b] ??= parts(KEY(b)));
  const av_of = new Map(); if (VERT && AVERT) for (const [k, v] of Object.entries(AVERT)) av_of.set(k, { ...v });
  if (VERT) {
    for (const r of h) if (!av_of.has(r.hierarchy_id)) av_of.set(r.hierarchy_id, { [r.vertical]: r.accounts });
    if (inc && inc.length) for (const u of incUids) av_of.set(u, Object.fromEntries(vcount(incBy.get(u).map((x) => (x.own_vert !== undefined ? x.own_vert : x.vertical)))));
  }
  const _avp = (hid, b) => { const v = vert_of.get(hid) ?? ''; return (v && v === _bp(b)[0]) ? meta.get(hid)[1] : 0; };
  const _av = (hid, b) => { const o = av_of.get(hid); const k = _bp(b)[0]; return o && k !== null && k in o ? o[k] : 0; };
  const _ag = (hid, b) => { const o = geo_of.get(hid); const k = _bp(b)[1]; return o && k in o ? o[k] : 0; };
  const pgeo_of = new Map(); for (const r of h) pgeo_of.set(r.hierarchy_id, r.acct_geo);
  if (inc && inc.length) for (const u of incUids) if (!pgeo_of.has(u)) pgeo_of.set(u, vcount(incBy.get(u).map((x) => x.region))[0][0]);
  const _agf = (hid, b) => (((pgeo_of.get(hid) ?? '') === _bp(b)[1]) ? 1 : 0);
  const al_v = (hid, b) => (FAM ? (_avp(hid, b) > 0 ? 1 : 0) : _av(hid, b));
  const al_g = (hid, b) => (FAM ? _agf(hid, b) : _ag(hid, b));
  const UW = FAM ? () => 1 : (u) => u.acc;
  const fav = z(), fag = z(); const held = new Set();
  const _fix = (hid, cur, book, outcome, acc, bear, cust) => {
    placed.set(hid, [book, outcome]);
    for (const d of [load_b, load_a, load_n, load_f, fixed_cnt]) if (!(book in d)) d[book] = 0;
    load_b[book] += bear; load_a[book] += acc; load_n[book] += 1; load_f[book] += cust;
    if (book === cur) fixed_cnt[book] += 1;
    fav[book] = (fav[book] || 0) + al_v(hid, book); fag[book] = (fag[book] || 0) + al_g(hid, book);
  };
  const quebec = [];
  for (const r of h) {
    const hid = r.hierarchy_id, cur = r.book, bear = r.bear, acc = r.accounts, cust = r.customer ? 1 : 0;
    const g = VERT ? r.cell : (REGIONS.includes(r.acct_geo) ? r.acct_geo : '');
    meta.set(hid, [cur, acc, r.bear_total, g, cust]);
    if (r.split_pin && !r.hard) _fix(hid, cur, cur, 'Retained (split from failing parent)', acc, bear, cust);
    else if (r.hard) _fix(hid, cur, cur, 'Hard lock (fixed)', acc, bear, cust);
    else if (r.forced_sc) placed.set(hid, ['', 'Leaves segment (forced: segment or country)']);
    else if (!r.in_balance) _fix(hid, cur, cur, 'Held in place (Quebec parent, not balanced)', acc, bear, cust);
    else if (r.forced_quebec) quebec.push([hid, cur, bear, acc, r.acct_geo, cust]);
    else if (VERT && r.no_vert) floaters.push({ hid, cur, bear, acc, cust, g: '', inc: false, nv: true, geo: REGIONS.includes(r.acct_geo) ? r.acct_geo : '' });
    else if (!g || !gbooks.has(g)) floaters.push({ hid, cur, bear, acc, cust, g: '', inc: false, nv: false });
    else units.push({ hid, cur, bear, acc, cust, g, inc: false });
  }
  for (const [hid, cur, bear, acc, geo, cust] of quebec) {
    const cands = books.filter((b) => (b.includes(qcTok) || qcBooks.has(b)) && BOOK_INDEX[b] === geo);
    if (cands.length) { const b = minBy(cands, (x) => load_b[x]); _fix(hid, cur, b, 'Quebec placement', acc, bear, cust); }
    else placed.set(hid, ['', 'Not placed: no Quebec book in region']);
  }
  if (inc && inc.length) {
    const gk = VERT ? 'cell' : 'region';
    for (const uid of incUids) {
      const s = incBy.get(uid); const g = s[0][gk];
      if (gbooks.has(g)) {
        const cu = ('cust_any' in s[0] && P.customer_rule === 'any_account') ? (s.some((x) => x.cust_any) ? 1 : 0) : (s[0].acv_hier_all > P.cust_threshold ? 1 : 0);
        meta.set(uid, ['', s.length, npSum(Float64Array.from(s.map((x) => x.bear))), g, cu]);
        units.push({ hid: uid, cur: '', bear: npSum(Float64Array.from(s.map((x) => x.bear))), acc: s.length, cust: cu, g, inc: true });
      }
    }
  }
  const _bkg = Object.fromEntries(books.map((b) => [b, KEY(b)]));
  const _tb = {}; for (const [G, bl] of gbooks) _tb[G] = (pySum(bl.map((b) => load_b[b])) + pySum(units.filter((u) => u.g === G).map((u) => u.bear))) / bl.length;
  const head = {}; for (const b of books) head[b] = _tb[_bkg[b]] - load_b[b];
  const _cur_tot = { ...load_b }; for (const u of units) if (u.cur in _cur_tot) _cur_tot[u.cur] += u.bear;
  for (const b of books) RK_ST[b] = [_cur_tot[b] > _tb[_bkg[b]] * (1 + P.bear_band), _cur_tot[b] > _tb[_bkg[b]]];
  const al = z(), mis = Object.fromEntries(books.map((b) => [b, []]));
  for (const u of units) { const c = u.cur; if (c in al) { if (u.g === _bkg[c]) al[c] += 1; else mis[c].push(u); } }
  const _pin = new Set();
  for (const b of books) {
    const need = req[b] - fixed_cnt[b] - al[b];
    if (need > 0 && mis[b].length) {
      const k = Math.min(need, mis[b].length);
      for (const u of rank(mis[b], k, head[b] / Math.max(req[b] - fixed_cnt[b], 1), RK, ...(RK_ST[b] || [false, false]))) {
        _pin.add(u.hid); _fix(u.hid, b, b, 'Retained (outside its own geography or cell; pinned to meet the retained floor)', u.acc, u.bear, u.cust); cls.set(u.hid, 'Mismatch kept (retained floor)');
      }
    }
  }
  const fl_by = {}; for (const f of floaters) if (f.cur in al) (fl_by[f.cur] ??= []).push(f);
  for (const b of books) {
    const need = req[b] - fixed_cnt[b] - al[b];
    if (need > 0 && fl_by[b] && fl_by[b].length) for (const u of choose(fl_by[b], Math.min(need, fl_by[b].length), 0)) {
      _pin.add(u.hid); _fix(u.hid, b, b, u.nv ? 'Retained (no usable vertical on the family; kept to meet the retained floor)' : 'Retained (no usable geography on the account; kept to meet the retained floor)', u.acc, u.bear, u.cust);
      cls.set(u.hid, u.nv ? 'No usable vertical' : 'No usable geography');
    }
  }
  floaters = floaters.filter((f) => !_pin.has(f.hid)); units = units.filter((u) => !_pin.has(u.hid));

  const MEGA = new Set(), SVk = {}, SGk = {}, MEM = {}, SB = {}, SF = {}, SA = {}, SN = {}, RET = {}, TBk = {}, TFk = {}, LO = {}, HI = {}, LF = {}, HF = {};
  const DEN = FAM ? SN : SA; const okret = (b, nr) => nr >= req[b] || nr >= RET[b];
  const diag = {}; const rm = (arr, x) => { const i = arr.indexOf(x); if (i >= 0) arr.splice(i, 1); };
  for (const [G, bl0] of gbooks) {
    const mv = units.filter((u) => u.g === G); const allbl = [...bl0]; const mega_here = [];
    for (;;) {
      const act = allbl.filter((b) => !mega_here.includes(b)); if (act.length <= 1) break;
      const TB0 = (pySum(act.map((b) => load_b[b])) + pySum(mv.map((u) => u.bear))) / act.length;
      const big = mv.filter((u) => u.bear > TB0 * (1 + P.bear_band)); if (!big.length) break;
      const u = maxBy(big, (x) => x.bear); rm(mv, u); rm(units, u);
      const dest = act.includes(u.cur) ? u.cur : minBy(act, (x) => [T((origN[x] || 0) > 0), load_b[x]]);
      _fix(u.hid, u.cur, dest, u.cur === dest ? 'Retained (stays in its book)' : (u.inc ? "Incoming (from outside the segment's books)" : 'Moved'), u.acc, u.bear, u.cust);
      cls.set(u.hid, 'Mega family (held aside; flagged for audit)'); mega_here.push(dest); MEGA.add(dest);
    }
    const bl = allbl.filter((b) => !mega_here.includes(b)); const n = bl.length;
    const tbb = P.mega_in_targets === false ? bl : allbl; const tn = tbb.length;
    const TB = (pySum(tbb.map((b) => load_b[b])) + pySum(mv.map((u) => u.bear))) / tn;
    const TA = (pySum(tbb.map((b) => load_a[b])) + pySum(mv.map((u) => u.acc))) / tn;
    const TF = (pySum(tbb.map((b) => load_f[b])) + pySum(mv.map((u) => u.cust))) / tn;
    const lo_b = TB * (1 - P.bear_band), hi_b = TB * (1 + P.bear_band), lo_f = TF * (1 - ep.fam_band), hi_f = TF * (1 + ep.fam_band);
    const sb = {}, sf = {}, sa = {}, mem = {}, ret = {};
    for (const b of bl) { sb[b] = load_b[b]; sf[b] = load_f[b]; sa[b] = load_a[b]; mem[b] = []; ret[b] = fixed_cnt[b]; RET[b] = ret[b]; }
    const pool = []; const bycur = new Map();
    for (const u of mv) { if (!u.inc && u.cur in mem) { if (!bycur.has(u.cur)) bycur.set(u.cur, []); bycur.get(u.cur).push(u); } else pool.push(u); }
    for (const [b, us] of bycur) {
      const k = Math.min(us.length, Math.max(0, req[b] - fixed_cnt[b])); const sb0 = sb[b] + pySum(us.map((u) => u.bear)); let us2 = [...us];
      if (ep.release_over_band && sb0 > hi_b) {
        let shed = sb0 - hi_b;
        for (const u of sortBy(us, (x) => -x.bear)) { if (shed <= 1e-9 || us2.length - 1 < k) break; us2 = us2.filter((x) => x !== u); shed -= u.bear; }
      }
      const kept = new Set(rank(us2, k, head[b] / Math.max(k, 1), RK, sb0 > hi_b, sb0 > TB));
      for (const u of us) { if (kept.has(u)) { mem[b].push(u); sb[b] += u.bear; sf[b] += u.cust; sa[b] += u.acc; ret[b] += 1; } else pool.push(u); }
    }
    for (const b of bl) {
      while (sb[b] > hi_b) {
        const cand = mem[b].filter((u) => u.cur === b); if (!cand.length || ret[b] - 1 < req[b]) break;
        const shed = sb[b] - hi_b; const big = cand.filter((u) => u.bear >= shed);
        const u = big.length ? minBy(big, (x) => x.bear) : maxBy(cand, (x) => x.bear);
        rm(mem[b], u); sb[b] -= u.bear; sf[b] -= u.cust; sa[b] -= u.acc; ret[b] -= 1; pool.push(u);
      }
    }
    for (const u of sortTuple(pool, (x) => [-x.bear, -x.cust, -x.acc])) {
      const sc = (b) => {
        const nb = sb[b] + u.bear, nf = sf[b] + u.cust;
        const viol = wb * (TB ? Math.max(0, nb - hi_b) / TB : 0) + wf * (TF ? Math.max(0, nf - hi_f) / TF : 0);
        return [pyRound(viol, 6), b === u.cur ? 0 : 1, TB ? wb * sb[b] / TB + (TF ? wf * sf[b] / TF : 0) : 0];
      };
      const b = minBy(bl, sc); mem[b].push(u); sb[b] += u.bear; sf[b] += u.cust; sa[b] += u.acc; if (u.cur === b) ret[b] += 1;
    }
    const lam = ep.lam; const dis = (u, a, d) => (u.inc ? 0 : (d === u.cur ? 0 : 1) - (a === u.cur ? 0 : 1)); const ok_ = (b, nr) => nr >= req[b] || nr >= ret[b];
    let it = 0;
    for (it = 0; it < ep.max_iter; it++) {
      const nm = {}; for (const b of bl) nm[b] = wb * (TB ? sb[b] / TB : 0) + wf * (TF ? sf[b] / TF : 0);
      const order = sortBy(bl, (x) => -nm[x]); const w = ep.pair_width; const over = order.slice(0, w), under = [...order].reverse().slice(0, w);
      let best = [-1e-12, null];
      over.forEach((a, ia) => { under.forEach((d, idd) => {
        if (a === d) return;
        const base = _f(sb[a], sf[a], TB, TF) + _f(sb[d], sf[d], TB, TF);
        for (const u of mem[a]) {
          const ra = ret[a] - T(u.cur === a), rd = ret[d] + T(u.cur === d);
          if (ok_(a, ra) && ok_(d, rd)) {
            const dl = _f(sb[a] - u.bear, sf[a] - u.cust, TB, TF) + _f(sb[d] + u.bear, sf[d] + u.cust, TB, TF) - base + lam * dis(u, a, d);
            if (dl < best[0]) best = [dl, ['m', u, a, d]];
          }
        }
        if (ia >= 3 || idd >= 3) return;
        const su = sortBy(mem[a], (x) => -x.bear), sv = sortBy(mem[d], (x) => -x.bear);
        const k = Math.max(1, Math.floor(su.length / ep.swap_sample)), k2 = Math.max(1, Math.floor(sv.length / ep.swap_sample));
        for (let i = 0; i < su.length; i += k) for (let j = 0; j < sv.length; j += k2) {
          const u = su[i], v = sv[j];
          const ra = ret[a] - T(u.cur === a) + T(v.cur === a), rd = ret[d] + T(u.cur === d) - T(v.cur === d);
          if (!(ok_(a, ra) && ok_(d, rd))) continue;
          const dl = (_f(sb[a] - u.bear + v.bear, sf[a] - u.cust + v.cust, TB, TF) + _f(sb[d] + u.bear - v.bear, sf[d] + u.cust - v.cust, TB, TF) - base + lam * (dis(u, a, d) + dis(v, d, a)));
          if (dl < best[0]) best = [dl, ['s', u, a, d, v]];
        }
      }); });
      if (best[1] === null) break;
      const mv_ = best[1]; const u = mv_[1], a = mv_[2], d = mv_[3];
      rm(mem[a], u); mem[d].push(u); sb[a] -= u.bear; sf[a] -= u.cust; sa[a] -= u.acc; sb[d] += u.bear; sf[d] += u.cust; sa[d] += u.acc;
      ret[a] -= T(u.cur === a); ret[d] += T(u.cur === d);
      if (mv_[0] === 's') { const v = mv_[4]; rm(mem[d], v); mem[a].push(v); sb[d] -= v.bear; sf[d] -= v.cust; sa[d] -= v.acc; sb[a] += v.bear; sf[a] += v.cust; sa[a] += v.acc; ret[d] -= T(v.cur === d); ret[a] += T(v.cur === a); }
    }
    if (it >= ep.max_iter) it = ep.max_iter - 1;
    diag[G] = { books: n, target_bear: TB, target_accounts: TA, target_customer_families: TF, iterations: it, movable: mv.length };
    for (const b of bl) {
      MEM[b] = mem[b]; SB[b] = sb[b]; SF[b] = sf[b]; SA[b] = sa[b]; SN[b] = load_n[b] + mem[b].length; RET[b] = ret[b];
      SVk[b] = (fav[b] || 0) + pySum(mem[b].map((u) => al_v(u.hid, b))); SGk[b] = (fag[b] || 0) + pySum(mem[b].map((u) => al_g(u.hid, b)));
      TBk[b] = TB; TFk[b] = TF; LO[b] = lo_b; HI[b] = hi_b; LF[b] = lo_f; HF[b] = hi_f;
    }
    for (const b of mega_here) { MEM[b] = []; SB[b] = load_b[b]; SF[b] = load_f[b]; SA[b] = load_a[b]; SN[b] = load_n[b]; RET[b] = fixed_cnt[b]; SVk[b] = fav[b] || 0; SGk[b] = fag[b] || 0; TBk[b] = TB; TFk[b] = TF; LO[b] = lo_b; HI[b] = hi_b; LF[b] = lo_f; HF[b] = hi_f; }
  }
  // ---- Phase B ----
  const klass = (u, d) => {
    const [uv, ur] = parts(u.g); const [dv, dr] = parts(KEY(d));
    if (u.g === KEY(d)) return 'home'; if (ur === dr && uv !== dv) return 'vertical';
    if (ur !== dr && adjGet(ur).has(dr)) return (uv === dv || uv === null) ? 'neighbor' : 'neighbor+vertical'; return null;
  };
  const stages = [];
  if (VERT && ep.trade_vertical) stages.push(new Set(['home', 'vertical']));
  if (ep.cross_region) stages.push((VERT && ep.trade_vertical) ? new Set(['home', 'vertical', 'neighbor']) : new Set(['home', 'neighbor']));
  if (ep.cross_region && VERT && ep.trade_vertical) stages.push(new Set(['home', 'vertical', 'neighbor', 'neighbor+vertical']));
  const allb = books.filter((b) => b in MEM && !MEGA.has(b));
  const bv = (b, x) => { const T_ = TBk[b]; return T_ ? (Math.max(0, x - HI[b]) + Math.max(0, LO[b] - x)) / T_ : 0.0; };
  const fv = (b, x) => { const T_ = TFk[b]; return T_ ? (Math.max(0, x - HF[b]) + Math.max(0, LF[b] - x)) / T_ : 0.0; };
  const _meets = (nv, ng, nsa, dims) => { if (nsa <= 0) return true; return ((!dims.includes('v') || gv === null || nv >= gv * nsa - 1e-9) && (!dims.includes('g') || gg === null || ng >= gg * nsa - 1e-9)); };
  const gate = (u, a, d, kl) => {
    if ((gv === null && gg === null) || kl === 'home') return true;
    const dims = { vertical: 'v', neighbor: 'g', 'neighbor+vertical': 'vg' }[kl]; const h_ = u.hid;
    return (_meets(SVk[a] - al_v(h_, a), SGk[a] - al_g(h_, a), DEN[a] - UW(u), dims) && _meets(SVk[d] + al_v(h_, d), SGk[d] + al_g(h_, d), DEN[d] + UW(u), dims));
  };
  let trades = 0;
  for (const allowed of stages) {
    for (let _i = 0; _i < ep.trade_iter; _i++) {
      const over = allb.filter((b) => SB[b] > HI[b]); const under = allb.filter((b) => SB[b] < LO[b]);
      if (!over.length && !under.length) break;
      let best = [-1e-9, null];
      const consider = (a, d) => {
        if (a === d) return;
        const x_a = SB[a] - TBk[a], x_d = TBk[d] - SB[d];
        const want = (x_a > 0 && x_d > 0) ? Math.min(x_a, x_d) : Math.max(x_a, x_d, 0);
        const cand = sortBy(MEM[a], (u) => u.bear); const keys = cand.map((u) => u.bear); if (!cand.length) return;
        let i = 0, hi = keys.length; while (i < hi) { const mid = (i + hi) >> 1; if (keys[mid] < want) i = mid + 1; else hi = mid; }
        for (let j = Math.max(0, i - 3); j < Math.min(cand.length, i + 3); j++) {
          const u = cand[j]; const kl = klass(u, d); if (kl === null || !allowed.has(kl)) continue;
          const ra = RET[a] - T(u.cur === a), rd = RET[d] + T(u.cur === d); if (!(okret(a, ra) && okret(d, rd))) continue;
          const nb_a = SB[a] - u.bear, nb_d = SB[d] + u.bear;
          const dbear = bv(a, nb_a) + bv(d, nb_d) - bv(a, SB[a]) - bv(d, SB[d]); if (dbear > -1e-6) continue;
          const dfam = fv(a, SF[a] - u.cust) + fv(d, SF[d] + u.cust) - fv(a, SF[a]) - fv(d, SF[d]);
          const dl = wb * dbear + wf * dfam + ep.lam * (u.inc ? 0 : (d === u.cur ? 0 : 1) - (a === u.cur ? 0 : 1));
          if (dl < best[0]) { if (!gate(u, a, d, kl)) { for (const x of [a, d]) if (SB[x] > HI[x] || SB[x] < LO[x]) held.add(x); continue; } best = [dl, [u, a, d]]; }
        }
      };
      for (const a of over) { const ra_ = parts(KEY(a))[1]; const ok = new Set([ra_, ...adjGet(ra_)]);
        for (const d of sortBy(allb.filter((x) => ok.has(parts(KEY(x))[1]) && x !== a), (x) => (TBk[x] ? SB[x] / TBk[x] : 0)).slice(0, 25)) consider(a, d); }
      for (const d of under) { const rd_ = parts(KEY(d))[1]; const ok = new Set([rd_, ...adjGet(rd_)]);
        for (const a of sortBy(allb.filter((x) => ok.has(parts(KEY(x))[1]) && x !== d), (x) => (TBk[x] ? -(SB[x] / TBk[x]) : 0)).slice(0, 25)) consider(a, d); }
      if (best[1] === null) break;
      const [u, a, d] = best[1];
      rm(MEM[a], u); MEM[d].push(u); SB[a] -= u.bear; SB[d] += u.bear; SF[a] -= u.cust; SF[d] += u.cust; SA[a] -= u.acc; SA[d] += u.acc; SN[a] -= 1; SN[d] += 1;
      RET[a] -= T(u.cur === a); RET[d] += T(u.cur === d); SVk[a] -= al_v(u.hid, a); SVk[d] += al_v(u.hid, d); SGk[a] -= al_g(u.hid, a); SGk[d] += al_g(u.hid, d); trades += 1;
    }
  }
  const KL = { home: 'Home cell', vertical: 'Other vertical, same region', neighbor: 'Neighbor region, same vertical', 'neighbor+vertical': 'Neighbor region, other vertical' };
  for (const b of allb) for (const u of MEM[b]) {
    placed.set(u.hid, [b, u.cur === b ? 'Retained (stays in its book)' : (u.inc ? "Incoming (from outside the segment's books)" : 'Moved')]);
    const k = klass(u, b); cls.set(u.hid, k === null ? 'Mismatch kept (retained floor)' : KL[k]);
    load_b[b] = SB[b]; load_a[b] = SA[b]; load_f[b] = SF[b]; load_n[b] = SN[b];
  }
  const gal = {}; for (const b of books) gal[b] = SGk[b] || 0;
  for (const u of sortTuple(floaters, (x) => [-x.bear, -x.cust])) {
    const gap = (b) => { const t = diag[KEY(b)] || {}; const TB = t.target_bear || 0, TF = t.target_customer_families || 0; return wb * (TB ? (TB - load_b[b]) / TB : 0) + wf * (TF ? (TF - load_f[b]) / TF : 0); };
    let ok_ = books.filter((x) => KEY(x) in diag);
    if (u.nv && u.geo) {
      const _r = new Set([u.geo, ...adjGet(u.geo)]); const _all = ok_.filter((x) => _r.has(parts(KEY(x))[1]));
      if (_all.length) {
        const _own = _all.filter((x) => parts(KEY(x))[1] === u.geo);
        const _bel = _own.filter((x) => gg !== null && gal[x] < gg * LD[x] - 1e-9);
        if (_bel.length) ok_ = _bel;
        else { const _adj = _all.filter((x) => !_own.includes(x) && (gg === null || gal[x] >= gg * (LD[x] + UW(u)) - 1e-9)); ok_ = (_own.length + _adj.length) ? [..._own, ..._adj] : _all; }
      }
    }
    const b = maxBy(ok_, gap);
    load_b[b] += u.bear; load_a[b] += u.acc; load_n[b] += 1; load_f[b] += u.cust; gal[b] += al_g(u.hid, b);
    placed.set(u.hid, [b, u.nv ? 'Placed to fill the largest gap (no usable vertical on the family)' : 'Placed to fill the largest gap (no usable geography on the account)']); cls.set(u.hid, u.nv ? 'No usable vertical' : 'No usable geography');
  }
  const pl = []; for (const [k, v] of placed) { const mt = meta.get(k); pl.push({ hierarchy_id: k, current_book: mt[0], proposed_book: v[0], outcome: v[1], accounts: mt[1], hierarchy_bear: mt[2], customer: mt[4], balance_group: mt[3], placement_class: cls.get(k) || '' }); }
  const fin_v = z(), fin_g = z(), fin_vf = z(), fin_gf = z(), fin_bf = z();
  for (const [hid_, [b_]] of placed) if (b_ in fin_v) {
    fin_v[b_] += _av(hid_, b_); fin_g[b_] += _ag(hid_, b_); const vf = _avp(hid_, b_) > 0 ? 1 : 0, gf = _agf(hid_, b_); fin_vf[b_] += vf; fin_gf[b_] += gf; fin_bf[b_] += (vf && gf);
  }
  const NaNv = NaN; const summ = [];
  const byProp = new Map(); for (const r of pl) { if (!byProp.has(r.proposed_book)) byProp.set(r.proposed_book, []); byProp.get(r.proposed_book).push(r); }
  const sumF = (rs, f) => npSum(Float64Array.from(rs.map(f)));
  for (const b of books) {
    const s = byProp.get(b) || []; const cur = h.filter((r) => r.book === b); const tg = diag[KEY(b)] || {};
    const TB = tg.target_bear ?? NaN, TA = tg.target_accounts ?? NaN, TF = tg.target_customer_families ?? NaN;
    const lo = TB * (1 - P.bear_band), hi = TB * (1 + P.bear_band), flo = TF * (1 - ep.fam_band), fhi = TF * (1 + ep.fam_band), alo = TA * (1 - ep.count_band), ahi = TA * (1 + ep.count_band);
    const bear_in = sumF(s, (r) => r.hierarchy_bear), acc_in = s.reduce((a, r) => a + r.accounts, 0), fam_in = s.reduce((a, r) => a + r.customer, 0);
    const stay = s.filter((r) => /^(Hard|Retained|Held)/.test(r.outcome)).length; const stay_cur = s.filter((r) => r.current_book === b).length;
    const nhard = s.filter((r) => r.outcome === 'Hard lock (fixed)').length; const bear_ok = lo <= bear_in && bear_in <= hi; const n_cur = cur.length; const left = n_cur - stay_cur;
    const fm = ep.align_basis === 'families'; const den = fm ? s.length : acc_in; const [fv_, fg_] = fm ? [fin_vf[b], fin_gf[b]] : [fin_v[b], fin_g[b]];
    const vgm = (gv !== null && den) ? fv_ >= gv * den - 1e-9 : null; const ggm = (gg !== null && den) ? fg_ >= gg * den - 1e-9 : null;
    const lf = s.filter((r) => r.placement_class === 'No usable vertical' || r.placement_class === 'No usable geography');
    summ.push({ book: b, balance_group: KEY(b), fy27_hierarchies: n_cur, proposed_hierarchies: s.length, proposed_accounts: acc_in, target_accounts: TA, accounts_band_low: alo, accounts_band_high: ahi, accounts_in_band: alo <= acc_in && acc_in <= ahi,
      proposed_bear: bear_in, target_bear: TB, bear_band_low: lo, bear_band_high: hi, bear_in_band: bear_ok, bear_vs_target: TB ? bear_in / TB - 1 : NaN,
      proposed_customer_families: fam_in, target_customer_families: TF, customer_families_band_low: flo, customer_families_band_high: fhi, customer_families_in_band: TF === TF ? (flo <= fam_in && fam_in <= fhi) : false,
      customer_families_vs_target: TF ? fam_in / TF - 1 : NaN, leftout_hierarchies: lf.length, leftout_accounts: lf.reduce((a, r) => a + r.accounts, 0), leftout_bear: sumF(lf, (r) => r.hierarchy_bear), leftout_customer_families: lf.reduce((a, r) => a + r.customer, 0),
      hard_locked: nhard, stays: stay_cur, moved_in: s.length - stay_cur, moved_out: left, retained_pct: n_cur ? stay_cur / n_cur : NaN, retained_required: req[b], retained_ok: n_cur === 0 || stay_cur >= req[b],
      disruption_pct: n_cur ? left / n_cur : NaN, disruption_cap: cap, within_disruption_cap: n_cur === 0 || left / n_cur <= cap + 1e-9,
      constrained: !bear_ok && (nhard > 0 || (n_cur && stay_cur <= req[b])), mega_family_book: MEGA.has(b),
      mismatch_kept: s.filter((r) => r.placement_class.startsWith('Mismatch')).length, other_vertical: s.filter((r) => r.placement_class === 'Other vertical, same region').length, neighbor_region: s.filter((r) => r.placement_class.startsWith('Neighbor')).length,
      vertical_aligned_pct: (VERT && acc_in) ? fin_v[b] / acc_in : NaN, geo_aligned_pct: acc_in ? fin_g[b] / acc_in : NaN,
      vertical_aligned_fam_pct: (VERT && s.length) ? fin_vf[b] / s.length : NaN, geo_aligned_fam_pct: s.length ? fin_gf[b] / s.length : NaN, geo_vert_aligned_fam_pct: (VERT && s.length) ? fin_bf[b] / s.length : NaN, align_basis: ep.align_basis,
      vertical_goal: gv !== null ? gv : NaN, geo_goal: gg !== null ? gg : NaN, vertical_goal_met: vgm, geo_goal_met: ggm,
      alignment_flag: (vgm === false || ggm === false) ? 'Goal not reachable under cap' : '', bear_held_by_alignment_goal: held.has(b) && !bear_ok });
  }
  diag._trades = trades; diag._align = { vert_goal: gv, geo_goal: gg, books_where_goal_blocked_a_trade: held.size, pin_swap_books: 0 };
  return [pl, summ, diag, ep];
}
export const ENGINE_SUMMARY_COLS = [['book','s'],['balance_group','s'],['fy27_hierarchies','i'],['proposed_hierarchies','i'],['proposed_accounts','i'],['target_accounts','f'],['accounts_band_low','f'],['accounts_band_high','f'],['accounts_in_band','b'],['proposed_bear','f'],['target_bear','f'],['bear_band_low','f'],['bear_band_high','f'],['bear_in_band','b'],['bear_vs_target','f'],['proposed_customer_families','i'],['target_customer_families','f'],['customer_families_band_low','f'],['customer_families_band_high','f'],['customer_families_in_band','b'],['customer_families_vs_target','f'],['leftout_hierarchies','i'],['leftout_accounts','i'],['leftout_bear','f'],['leftout_customer_families','i'],['hard_locked','i'],['stays','i'],['moved_in','i'],['moved_out','i'],['retained_pct','f'],['retained_required','i'],['retained_ok','b'],['disruption_pct','f'],['disruption_cap','f'],['within_disruption_cap','b'],['constrained','b'],['mega_family_book','b'],['mismatch_kept','i'],['other_vertical','i'],['neighbor_region','i'],['vertical_aligned_pct','f'],['geo_aligned_pct','f'],['vertical_aligned_fam_pct','f'],['geo_aligned_fam_pct','f'],['geo_vert_aligned_fam_pct','f'],['align_basis','s'],['vertical_goal','f'],['geo_goal','f'],['vertical_goal_met','o'],['geo_goal_met','o'],['alignment_flag','s'],['bear_held_by_alignment_goal','b']];
export const PLACEMENT_COLS = [['hierarchy_id','s'],['current_book','s'],['proposed_book','s'],['outcome','s'],['accounts','i'],['hierarchy_bear','f'],['customer','i'],['balance_group','s'],['placement_class','s']];
