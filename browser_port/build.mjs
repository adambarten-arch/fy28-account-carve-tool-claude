// JavaScript port of build_carve.py (engine method). Logic is a line-by-line translation; comments name the Python step.
import { pySum, npSum, groupSum, roundHalfEven, pyRound, npQuantile, toNum, nz, stableSortBy, modeFirst, pdSortValues } from './pyrt.mjs';
import { toCsv } from './csvio.mjs';
import { runEngine } from './engine.mjs';
import { dataGaps } from './datagaps.mjs';

const EP_KEYS = { ranking: 's', release_over_band: 'b', rank_seed: 'i', geo_align_goal: 'f', vert_align_goal: 'f', fam_band: 'f', w_bear: 'f', w_fam: 'f', cross_region: 'b', trade_vertical: 'b', align_basis: 's', geo_align_goal_fam: 'f', vert_align_goal_fam: 'f' };
const GOALS = ['geo_align_goal', 'vert_align_goal', 'geo_align_goal_fam', 'vert_align_goal_fam'];
const T = (s) => s.trim();
const bool = (v) => ['1', 'true', 'yes', 'on'].includes(String(v).toLowerCase());
const stop = (m) => { throw new Error('STOP: ' + m); };
const sum1 = (a) => npSum(Float64Array.from(a));  // Series.sum()

export function neededColumns(SEG, extra = []) {
  const HARD = SEG.hard_lock_rules; const c = new Set(['Account: ID', 'Account: Ult Parent ID', 'Book: Name', 'billing_state', 'billing_country', 'FY27 Global Geography Segment', 'active_acv_usd',
    'ASA New BEAR (Account Ext)', 'ASA New BEAR: Hierarchy AGG (Account Ext)', 'Carving Account Book Segment (Account Id)', 'child/parent', 'Account Book Status - NEW', 'Account Book Status']);
  for (const x of (HARD.columns || [])) c.add(x.trim());
  for (const x of (SEG.other_lock_columns || [])) c.add(x.trim());
  if (SEG.verticals) c.add(SEG.verticals.source_column);
  for (const x of extra) c.add(x);
  return c;
}

export function loadDbx(records, SEG) { // records: arrays of fields, record 0 skipped (header=1), record 1 = header
  const hdr = records[1].map((c) => c.replace(/\n/g, ' ').trim());
  const need = neededColumns(SEG); const pos = []; hdr.forEach((c, i) => { if (need.has(c)) pos.push([c, i]); });
  const rows = new Array(records.length - 2);
  for (let r = 2; r < records.length; r++) { const o = {}; const rec = records[r]; for (const [c, i] of pos) o[c] = i < rec.length ? rec[i] : ''; rows[r - 2] = o; }
  return { columns: new Set(hdr), rows };
}


// Streaming loader: same result as loadDbx(records) without holding every column of every record.
export function makeDbxLoader(SEG, parser, onProgress) {
  let n = 0; let hdr = null; let pos = null; const rows = []; const intern = new Map();
  const LOW = new Set(['billing_state', 'billing_country', 'FY27 Global Geography Segment', 'Carving Account Book Segment (Account Id)', 'child/parent', 'Account Book Status - NEW', 'Account Book Status', 'Book: Name']);
  const onRow = (rec) => {
    if (n === 0) { n++; return; }
    if (n === 1) {
      n++; hdr = rec.map((c) => c.replace(/\n/g, ' ').trim()); const need = neededColumns(SEG); pos = [];
      hdr.forEach((c, i) => { if (need.has(c)) pos.push([c, i, LOW.has(c) || (SEG.verticals && c === SEG.verticals.source_column) || (SEG.hard_lock_rules.columns || []).concat(SEG.other_lock_columns || []).some((x) => x.trim() === c)]); });
      const keep = new Array(hdr.length).fill(false); for (const [, i] of pos) keep[i] = true; parser.setKeep(keep); return;
    }
    n++; const o = {};
    for (const [c, i, low] of pos) { let v = i < rec.length ? rec[i] : ''; if (low) { const t = intern.get(v); if (t === undefined) intern.set(v, v); else v = t; } o[c] = v; }
    rows.push(o); if (onProgress && (rows.length & 16383) === 0) onProgress(rows.length);
  };
  return { onRow, finish() { if (!hdr) throw new Error('STOP: the DBX file has no header row (expected the header on the second row)'); return { columns: new Set(hdr), rows }; } };
}

export function runBuild({ dbx, seg: SEG, segKey, sets = [], iteration = '', today, dbxName = '' }) {
  const df = dbx.rows; const dfCols = dbx.columns;
  const P = { ...SEG.params };
  if (P.customer_rule === undefined) P.customer_rule = 'any_account';
  if (!['any_account', 'aggregated'].includes(P.customer_rule)) stop('customer_rule must be any_account or aggregated');
  if (P.account_tests === undefined) P.account_tests = true;
  if (P.mega_in_targets === undefined) P.mega_in_targets = true;
  if ('disruption_cap' in P) P.retained_target = pyRound(1 - P.disruption_cap, 10);
  const EPO = {};
  for (const kv of sets) {
    const k = kv.slice(0, kv.indexOf('=')), v = kv.slice(kv.indexOf('=') + 1);
    if (k in EP_KEYS) {
      if (GOALS.includes(k) && ['', 'none', 'null'].includes(v.trim().toLowerCase())) { EPO[k] = null; continue; }
      const t = EP_KEYS[k]; EPO[k] = t === 'b' ? bool(v) : t === 'f' ? parseFloat(v) : t === 'i' ? parseInt(v, 10) : v; continue;
    }
    if (k === 'legacy_customer_rule') { P.legacy_customer_rule = bool(v); continue; }
    if (!(k in P)) throw new Error('unknown parameter ' + k);
    P[k] = typeof P[k] === 'boolean' ? ['1', 'true', 'yes'].includes(v.toLowerCase()) : typeof P[k] === 'number' ? Number(v) : v;
  }
  if ('disruption_cap' in P && !sets.some((kv) => kv.split('=')[0] === 'retained_target')) P.retained_target = pyRound(1 - P.disruption_cap, 10);
  const BOOK_INDEX = SEG.book_index, NEW_BOOKS = SEG.new_books, HARD = SEG.hard_lock_rules;
  const REGIONS = [...new Set(Object.values(BOOK_INDEX))].sort();
  const VERT = SEG.verticals || null; const BOOK_CELLS = SEG.book_cells || {};
  const KEY = (b) => (VERT && b in BOOK_CELLS ? BOOK_CELLS[b].vertical + '|' + BOOK_CELLS[b].region : (b in BOOK_INDEX ? BOOK_INDEX[b] : ''));
  if (VERT) {
    const pb = []; const a = Object.keys(BOOK_CELLS), b = Object.keys(BOOK_INDEX);
    const sd = [...a.filter((x) => !(x in BOOK_INDEX)), ...b.filter((x) => !(x in BOOK_CELLS))];
    if (sd.length) pb.push('book_cells and book_index list different books: ' + sd.slice(0, 10));
    for (const [bk, c] of Object.entries(BOOK_CELLS)) { if (!VERT.values.includes(c.vertical)) pb.push(`${bk}: vertical not in values`); if (BOOK_INDEX[bk] !== c.region) pb.push(`${bk}: book_index region differs`); }
    if (pb.length) stop('settings file inconsistent: ' + pb.slice(0, 10).join('; '));
  }
  if (!('columns' in HARD)) stop('this settings file uses the legacy lock rules, which the browser version does not run');
  if (HARD.columns.length !== 1) stop('a segment has exactly one hard-lock source column');
  P._rules_version = 'lock-rules-2026-10-30';
  P._segment_file = segKey + '.json'; P._iteration = iteration; P._overrides = sets;

  // ---- load ----
  const bf = new RegExp(P.book_filter); const excl = new Set(SEG.exclude_books || []);
  for (const r of df) { r.acv = nz(toNum(r.active_acv_usd)); r.bear_acct = nz(toNum(r['ASA New BEAR (Account Ext)'])); r.bear_hier = nz(toNum(r['ASA New BEAR: Hierarchy AGG (Account Ext)'])); }
  const mRows = []; // m: rows in the segment's books; wrapper with derived fields, r = df row
  df.forEach((r, i) => { if (bf.test(r['Book: Name']) && !excl.has(r['Book: Name'])) mRows.push({ i, r }); });
  const m = mRows;
  for (const x of m) x.uid = x.r['Account: Ult Parent ID'];
  if (VERT) {
    const vc = VERT.source_column; if (!dfCols.has(vc)) stop(`vertical column ${vc} is missing from the DBX file`);
    const raw = new Set(df.map((r) => T(r[vc]))); const bad = (VERT.stop_on_raw_values || []).filter((v) => raw.has(v));
    if (bad.length) stop(`column ${vc} holds raw value(s) ${bad}; the export formula should have mapped them`);
    for (const x of m) x.vert_raw = T(x.r[vc]);
  }
  if (P.customer_rule === 'aggregated' && !P.legacy_customer_rule) stop('customer_rule=aggregated is retired (Nov 20, Adam). New runs use any_account (an account is a customer when active_acv_usd > 0; a family is a customer when any account in it is). To reproduce an earlier run add --set legacy_customer_rule=true');
  const ACCT = !!P.account_tests; const segv = P.fy28_segment.split('|');
  for (const r of df) { r._pass = segv.includes(r['Carving Account Book Segment (Account Id)']) && r.billing_country === P.country; r._unit = r['Account: Ult Parent ID']; }
  for (const x of m) x._pass = x.r._pass;
  let allAcv, anyCust; let dpu = null;
  allAcv = groupSum(df.map((r) => r['Account: Ult Parent ID']), df.map((r) => r.acv));
  anyCust = new Map(); for (const r of df) { if (r.acv > P.cust_threshold) anyCust.set(r['Account: Ult Parent ID'], true); else if (!anyCust.has(r['Account: Ult Parent ID'])) anyCust.set(r['Account: Ult Parent ID'], false); }
  if (ACCT) {
    const fpFam = new Set(); for (const x of m) if (x.r['child/parent'] === 'Parent' && !x._pass) fpFam.add(x.uid);
    const hasPar = new Set(); for (const r of df) if (r['child/parent'] === 'Parent') hasPar.add(r['Account: Ult Parent ID']);
    for (const x of m) if (!hasPar.has(x.uid)) fpFam.add(x.uid);  // Nov 20 (Adam): a family with no parent row has no ultimate parent; its passing children stay together as their own unit
    for (const r of df) if (fpFam.has(r['Account: Ult Parent ID']) && r._pass && r['child/parent'] === 'Child') r._unit = r['Account: Ult Parent ID'] + '|S';
    for (const x of m) x.uid = x.r._unit;
    const seen = new Set(); dpu = []; for (const r of df) { if (!r._pass) continue; if (seen.has(r['Account: ID'])) continue; seen.add(r['Account: ID']); dpu.push(r); }
    allAcv = groupSum(dpu.map((r) => r._unit), dpu.map((r) => r.acv));
    anyCust = new Map(); for (const r of dpu) { if (r.acv > P.cust_threshold) anyCust.set(r._unit, true); else if (!anyCust.has(r._unit)) anyCust.set(r._unit, false); }
  }
  for (const x of m) x.acv_hier_all = allAcv.get(x.uid) || 0;
  const lockText = (r) => { let out = ''; for (const c of HARD.columns) { let t = T(r[c.trim()]); if (t === '' || t === '0') t = ''; if (HARD.values && !HARD.values.includes(t)) t = ''; out = out === '' ? t : (t === '' ? out : out + ', ' + t); } return out; };
  for (const c of HARD.columns) if (!dfCols.has(c.trim())) stop(`hard-lock column(s) missing from the DBX file: ${c}. A run must not carry zero hard locks by accident.`);
  if (!df.some((r) => lockText(r) !== '')) stop(`hard-lock column(s) ${HARD.columns} have no values in the DBX file.`);
  for (const x of m) x.lock_text = lockText(x.r);
  const IGNORED = {};
  if (HARD.values) for (const c of HARD.columns) for (const r of df) { const t = T(r[c.trim()]); if (t !== '' && t !== '0' && !HARD.values.includes(t)) IGNORED[t] = (IGNORED[t] || 0) + 1; }
  for (const x of m) { x.gt = x.lock_text !== ''; x.fp = false; x.qc = T(x.r.billing_state).toLowerCase() === 'quebec' && P.quebec_exception; }

  // ---- step 2: roll up to hierarchies ----
  const agg = new Map();
  for (const x of m) { let a = agg.get(x.uid); if (!a) { a = { any_gt: false, any_fp: false, any_qc: false, n: 0 }; agg.set(x.uid, a); } a.any_gt ||= x.gt; a.any_qc ||= x.qc; a.n++; }
  const h = [];
  for (const x of m) {
    if (x.r['child/parent'] !== 'Parent') continue; const a = agg.get(x.uid); const r = x.r;
    h.push({ hierarchy_id: x.uid, book: r['Book: Name'], region: r['Book: Name'] in BOOK_INDEX ? BOOK_INDEX[r['Book: Name']] : 'Unmapped',
      is_qc_book: (r['Book: Name'].includes(P.quebec_book_token) || (P.quebec_books || []).includes(r['Book: Name'])) && P.quebec_exception,
      accounts: a.n, bear: r.bear_hier, acv_parent: r.acv, acv_hier: x.acv_hier_all,
      customer: P.customer_rule === 'any_account' ? (anyCust.get(x.uid) || false) : x.acv_hier_all > P.cust_threshold,
      acct_geo: r['FY27 Global Geography Segment'], billing_state: r.billing_state, fy28_segment: r['Carving Account Book Segment (Account Id)'], country: r.billing_country,
      has_quebec: a.any_qc, parent_qc: x.qc, gt_flag: a.any_gt, fp_flag: false, vert_raw: x.vert_raw });
  }
  const mByUid = new Map(); for (const x of m) { let l = mByUid.get(x.uid); if (!l) { l = []; mByUid.set(x.uid, l); } l.push(x); }
  if (ACCT) {
    const hById = new Map(); for (const r of h) if (!hById.has(r.hierarchy_id)) hById.set(r.hierarchy_id, r);
    for (const u of [...mByUid.keys()].filter((k) => k.endsWith('|S')).sort()) {
      const g = mByUid.get(u); const pp = hById.get(u.slice(0, -2)); const pr = pp ? { ...pp } : { ...h[0], bear: 0.0 }; const bk = modeFirst(g.map((x) => x.r['Book: Name']));
      if (VERT) pr.vert_raw = modeFirst(g.map((x) => T(x.r[VERT.source_column])));  // Nov 20 (Adam): a split or orphan unit takes the most common vertical of its passing children
      Object.assign(pr, { hierarchy_id: u, book: bk, region: bk in BOOK_INDEX ? BOOK_INDEX[bk] : 'Unmapped', is_qc_book: false, acv_parent: 0.0, acv_hier: allAcv.get(u) || 0,
        customer: P.customer_rule !== 'aggregated' ? (anyCust.get(u) || false) : (allAcv.get(u) || 0) > P.cust_threshold,
        acct_geo: modeFirst(g.map((x) => x.r['FY27 Global Geography Segment'])), billing_state: g[0].r.billing_state, fy28_segment: segv[0], country: P.country,
        has_quebec: false, parent_qc: false, gt_flag: g.some((x) => x.gt), fp_flag: false });
      h.push(pr);
    }
  }
  for (const r of h) { r.split_pin = ACCT ? r.hierarchy_id.endsWith('|S') : false; r.geo_aligned = r.acct_geo === r.region; }
  if (VERT) for (const r of h) {
    r.vertical = VERT.values.includes(r.vert_raw) ? r.vert_raw : ''; r.no_vert = r.vertical === '';
    r.book_vert = (BOOK_CELLS[r.book] || {}).vertical || ''; r.vert_aligned = !r.no_vert && r.vertical === r.book_vert;
    r.cell = (r.no_vert || !REGIONS.includes(r.acct_geo)) ? '' : r.vertical + '|' + r.acct_geo;
  } else for (const r of h) { r.no_vert = false; r.vert_aligned = false; r.cell = ''; }
  if (ACCT) {
    const dpb = groupSum(dpu.map((r) => r._unit), dpu.map((r) => r.bear_acct)); const dpn = new Map(); for (const r of dpu) dpn.set(r._unit, (dpn.get(r._unit) || 0) + 1);
    const mv = new Map(); for (const [k, v] of dpb) if (k.endsWith('|S')) mv.set(k.slice(0, -2), v);
    for (const r of h) r.bear = r.bear - (r.hierarchy_id.endsWith('|S') ? 0.0 : (mv.get(r.hierarchy_id) || 0));
    for (const r of h) if (segv.includes(r.fy28_segment) && r.country === P.country) { r.bear = dpb.get(r.hierarchy_id) || 0; r.accounts = dpn.get(r.hierarchy_id) || 0; }
  }
  for (const r of h) r.bear_total = r.bear;

  // ---- step 3/4 ----
  for (const r of h) {
    r.seg_fail = !segv.includes(r.fy28_segment); r.cty_fail = r.country !== P.country; r.fail = r.seg_fail || r.cty_fail;
    r.lock_any = r.gt_flag; r.lock_not_honored = r.lock_any && r.fail;
    r.nh_reason = r.lock_not_honored ? (r.seg_fail && r.cty_fail ? 'parent fails segment and country checks' : r.seg_fail ? 'parent fails segment check' : 'parent fails country check') : '';
    r.hard_gt = r.lock_any && !r.fail; r.hard_fp = false; r.hard = r.hard_gt;
    r.forced_segment = r.seg_fail && !r.hard; r.forced_geography = r.cty_fail && !r.hard && !r.seg_fail; r.forced_sc = r.fail && !r.hard;
  }
  const famReason = (g) => {
    const p = g.filter((x) => x.r['child/parent'] === 'Parent');
    if (p.length && p[0].lock_text) return p[0].lock_text;
    const seen = []; for (const x of stableSortBy(g, (x) => x.r['Account: ID'])) { const t = x.lock_text; if (t && !seen.includes(t)) seen.push(t); } return seen.join(' | ');
  };
  const famMap = new Map(); for (const [u, g] of mByUid) famMap.set(u, famReason(g));
  for (const r of h) { r.family_lock_reason = famMap.get(r.hierarchy_id) || ''; }
  for (const r of h) {
    r.forced_quebec = r.has_quebec && !r.hard && !r.is_qc_book && !r.forced_sc; r.forced = r.forced_sc || r.forced_quebec;
    r.in_balance = P.balance_excludes_quebec_parent ? (!r.parent_qc) || (r.hard && !r.is_qc_book) : true;
    r.bear = r.in_balance ? r.bear_total : 0.0; r.cust_bal = r.customer && r.in_balance; r.gt_stays_despite_fail = false;
  }

  // ---- step 5: size each book ----
  const books = [...new Set([...h.map((r) => r.book), ...Object.keys(BOOK_INDEX)])].sort();
  const hByBook = new Map(books.map((b) => [b, []])); for (const r of h) hByBook.get(r.book).push(r);
  const sz = {}; for (const b of books) { const s = hByBook.get(b); const N = s.length; const req = Math.ceil(P.retained_target * N - 1e-9); const H = s.filter((r) => r.hard).length; sz[b] = { N, req, H, soft_needed: Math.max(0, req - H) }; }
  const G = VERT ? 'cell' : 'region';
  let inscope = h.filter((r) => !r.forced_sc); if (VERT) inscope = inscope.filter((r) => r.cell !== '');
  let inc = [];
  if (P.include_incoming_in_target) {
    const hset = new Set(h.map((r) => r.hierarchy_id)); let pv = null;
    if (VERT) { pv = new Map(); for (const r of df) if (r['child/parent'] === 'Parent' && !pv.has(r['Account: Ult Parent ID'])) pv.set(r['Account: Ult Parent ID'], T(r[VERT.source_column])); }
    for (const r of df) {
      if (!(segv.includes(r['Carving Account Book Segment (Account Id)']) && r.billing_country === P.country && !bf.test(r['Book: Name']))) continue;
      const x = { r, uid: r['Account: Ult Parent ID'], bear: r.bear_acct, acv: r.acv, acv_hier_all: allAcv.get(r['Account: Ult Parent ID']) || 0, cust_any: anyCust.get(r['Account: Ult Parent ID']) || false, region: r['FY27 Global Geography Segment'] };
      if (VERT) { x.vertical = pv.get(x.uid) || ''; x.own_vert = T(r[VERT.source_column]); if (!VERT.values.includes(x.vertical)) continue; x.cell = x.vertical + '|' + x.region; }
      x.qc = T(r.billing_state).toLowerCase() === 'quebec' && P.quebec_exception;
      if (ACCT) x.uid = r._unit;
      if (hset.has(x.uid) || x.qc || !REGIONS.includes(x.region)) continue;
      inc.push(x);
    }
  }
  const addMaps = (a, b) => { const o = new Map(); for (const k of new Set([...a.keys(), ...b.keys()])) o.set(k, (a.get(k) || 0) + (b.get(k) || 0)); return o; };
  let regBear = groupSum(inscope.map((r) => r[G]), inscope.map((r) => r.bear));
  if (inc.length) regBear = addMaps(regBear, groupSum(inc.map((x) => x[G]), inc.map((x) => x.bear)));
  const countBy = (arr, f) => { const o = new Map(); for (const a of arr) { const k = f(a); o.set(k, (o.get(k) || 0) + 1); } return o; };
  const regBooksAll = countBy(Object.keys(BOOK_INDEX), KEY);
  const hbSet = new Set(h.map((r) => r.book)); const regBooksExisting = countBy(Object.keys(BOOK_INDEX).filter((b) => hbSet.has(b)), KEY);
  const regBooks = P.include_new_books_in_target ? regBooksAll : regBooksExisting; const regBooksAlt = P.include_new_books_in_target ? regBooksExisting : regBooksAll;
  const ratio = (num, den) => { const o = {}; for (const k of new Set([...num.keys(), ...den.keys()])) { const a = num.get(k), b = den.get(k); o[k] = (a === undefined || b === undefined) ? NaN : a / b; } return o; };
  const regTarget = ratio(regBear, regBooks), regTargetAlt = ratio(regBear, regBooksAlt);
  let regCust = countBy(inscope.filter((r) => r.cust_bal), (r) => r[G]);
  if (inc.length) regCust = addMaps(regCust, countBy(P.customer_rule === 'any_account' ? inc.filter((x) => x.cust_any) : inc.filter((x) => x.acv_hier_all > P.cust_threshold), (x) => x[G]));
  const regCustTarget = ratio(regCust, regBooks);

  // ---- step 6: release marking ----
  for (const r of h) { r.release = false; r.release_reason = ''; }
  const relInfo = {};
  for (const b of books) {
    const s = hByBook.get(b); if (!s.length) continue; const tgt = regTarget[KEY(b)]; if (tgt === undefined || Number.isNaN(tgt)) continue;
    const hi = tgt * (1 + P.bear_band); const base = sum1(s.filter((r) => !r.forced).map((r) => r.bear)); const shed = base - hi;
    if (shed > 0) {
      const cand = pdSortValues(s.filter((r) => !r.hard && !r.forced && !r.no_vert && !r.split_pin && r.bear > 0), (r) => r.bear, true);
      const maxRel = Math.max(0, cand.length - sz[b].soft_needed); let cum = 0.0; const ids = [];
      for (const r of cand) { if (cum >= shed || ids.length >= maxRel) break; ids.push(r); cum += r.bear; }
      for (const r of ids) { r.release = true; r.release_reason = 'over BEAR band: release largest non-locked'; }
      relInfo[b] = [shed, ids.length, cum, maxRel];
    } else relInfo[b] = [0.0, 0, 0.0, 0];
  }
  // ---- step 7/8: stratified soft-lock fill ----
  for (const r of h) { r.soft = false; r.soft_source = ''; }
  const fillInfo = {};
  const strat = (cand, k, custTarget) => {
    const n = cand.length; if (k <= 0 || n === 0) return []; if (k >= n) return cand.slice();
    const c = pdSortValues(cand, (r) => r.bear);
    const edges = []; const step = n / k; for (let i = 0; i <= k; i++) edges.push(i * step); edges[k] = n;
    const chosen = []; let ncust = 0;
    for (let i = 0; i < k; i++) {
      const lo = roundHalfEven(edges[i]); const hi = Math.max(roundHalfEven(edges[i + 1]), roundHalfEven(edges[i]) + 1);
      const centre = (lo + hi - 1) / 2.0;
      const wantCust = chosen.length ? (ncust / Math.max(chosen.length, 1)) < custTarget : custTarget >= 0.5;
      let best = null, bsc = null;
      for (let pos = lo; pos < Math.min(hi, n); pos++) {
        const r = c[pos]; let sc;
        if (VERT) sc = [r.customer === wantCust ? 0 : 1, (r.geo_aligned && r.vert_aligned) ? 0 : 1, r.geo_aligned ? 0 : 1, r.vert_aligned ? 0 : 1, Math.abs(pos - centre)];
        else sc = [r.customer === wantCust ? 0 : 1, r.geo_aligned ? 0 : 1, Math.abs(pos - centre)];
        let less = false; if (bsc === null) less = true; else for (let j = 0; j < sc.length; j++) { if (sc[j] < bsc[j]) { less = true; break; } if (sc[j] > bsc[j]) break; }
        if (less) { best = r; bsc = sc; }
      }
      chosen.push(best); ncust += best.customer ? 1 : 0;
    }
    return chosen;
  };
  for (const b of books) {
    const s = hByBook.get(b);
    if (!s.length) { fillInfo[b] = { pool_non_qc: 0, pool_qc: 0, placed: 0, placed_non_qc: 0, placed_qc: 0, n_step: NaN }; continue; }
    let need = sz[b].soft_needed; const pins = s.filter((r) => r.split_pin && !r.hard && !r.forced);
    for (const r of pins) { r.soft = true; r.soft_source = 'Split unit retained (parent fails)'; }
    need = Math.max(0, need - pins.length);
    const pool = s.filter((r) => !r.hard && !r.forced && !r.release && !r.no_vert && !r.split_pin);
    const nonQ = pool.filter((r) => !r.has_quebec); const q = (s[0].is_qc_book && P.quebec_soft_lock_in_qc_books) ? pool.filter((r) => r.has_quebec) : [];
    const elig = s.filter((r) => !r.forced && r.in_balance); const share = elig.length ? elig.filter((r) => r.customer).length / elig.length : 0.5;
    const takeNq = Math.min(need, nonQ.length); const pickNq = strat(nonQ, takeNq, share); const pickQ = strat(q, Math.min(need - takeNq, q.length), share);
    for (const r of pickNq) { r.soft = true; r.soft_source = 'non-Quebec stratified'; }
    for (const r of pickQ) { r.soft = true; r.soft_source = 'Quebec account in Quebec book'; }
    fillInfo[b] = { pool_non_qc: nonQ.length, pool_qc: q.length, placed: pickNq.length + pickQ.length, placed_non_qc: pickNq.length, placed_qc: pickQ.length, n_step: takeNq ? nonQ.length / takeNq : NaN };
  }
  for (const r of h) r.bear_tier = '';
  for (const b of books) {
    const s = hByBook.get(b); if (!s.length) continue; const poolAll = s.filter((r) => !r.hard && !r.forced).map((r) => r.bear); if (!poolAll.length) continue;
    const sv = Float64Array.from(poolAll).sort(); const q1 = npQuantile(sv, 1 / 3), q2 = npQuantile(sv, 2 / 3);
    for (const r of s) r.bear_tier = r.bear <= q1 ? 'Low' : r.bear <= q2 ? 'Mid' : 'High';
  }
  for (const r of h) {
    r.final_status = r.hard_gt ? 'Hard lock' : r.hard_fp ? 'Hard lock: FP' : r.forced_segment ? 'Forced move: FY28 segment' : r.forced_geography ? 'Forced move: FY28 country' : r.forced_quebec ? 'Forced move: Quebec placement' : r.soft ? 'Soft lock' : r.release ? 'Released (over BEAR band)' : 'Unlocked (Fullcast decides)';
    r.locked = r.hard || r.soft;
    r.reason_code = r.final_status === 'Soft lock' ? 'Soft lock: stratified rank by BEAR' : r.final_status.startsWith('Forced') ? r.final_status : '';
    if (r.final_status === 'Hard lock') r.reason_code = r.family_lock_reason;
    r.final_book_if_locked = r.locked ? r.book : '';
  }
  return { P, SEG, segKey, df, m, h, books, hByBook, sz, regTarget, regTargetAlt, regCustTarget, inc, relInfo, fillInfo, ACCT, VERT, KEY, BOOK_INDEX, BOOK_CELLS, REGIONS, mByUid, allAcv, anyCust, dpu, segv, bf, EPO, HARD, IGNORED, lockText, dfCols, today, iteration, dbxName, sets, famMap, NEW_BOOKS };
}
