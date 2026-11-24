import { npSum, pyRound, roundHalfEven, stableSortBy, toNum } from './pyrt.mjs';
import { toCsv } from './csvio.mjs';
import { runEngine, ENGINE_SUMMARY_COLS, PLACEMENT_COLS } from './engine.mjs';
import { dataGaps } from './datagaps.mjs';
const T = (s) => s.trim();
const sum1 = (a) => npSum(Float64Array.from(a));
const truthy = (x) => x !== 0;  // Python truthiness for floats (NaN is truthy)
const pct0 = (x) => String(roundHalfEven(pyRound(x * 100, 6)));
const fmtPct = (x, plus = false) => { const v = pyRound(x * 100, 0); const t = String(Math.abs(v)); return (v < 0 ? '-' : plus ? '+' : '') + t + '%'; };
const comma0 = (x) => { const v = pyRound(x, 0); const s = String(Math.abs(v)); return (v < 0 ? '-' : '') + s.replace(/\B(?=(\d{3})+(?!\d))/g, ','); };
const f2 = (x) => pyRound(x, 2).toFixed(2);

export function finish(c) {
  const { P, SEG, segKey, df, m, h, books, hByBook, sz, regTarget, regTargetAlt, regCustTarget, inc, relInfo, fillInfo, ACCT, VERT, KEY, BOOK_INDEX, BOOK_CELLS, REGIONS, mByUid, segv, bf, HARD, IGNORED, dfCols, today, iteration, sets, EPO } = c;
  const label = SEG.segment_label || P.segment_name; const out = {};
  const nan = NaN; const cnt = (a, f) => a.filter(f).length;
  // ---------------- book summary ----------------
  const S = [];
  for (const b of books) {
    const s = hByBook.get(b); const N = s.length; const reg = b in BOOK_INDEX ? BOOK_INDEX[b] : 'Unmapped';
    const tgt = KEY(b) in regTarget ? regTarget[KEY(b)] : NaN; const ctgt = KEY(b) in regCustTarget ? regCustTarget[KEY(b)] : NaN;
    const lo = tgt * (1 - P.bear_band), hi = tgt * (1 + P.bear_band); const isNew = N === 0; const f = fillInfo[b]; const ret = s.filter((r) => r.locked);
    const nf = s.filter((r) => !r.forced); const forcedN = cnt(s, (r) => r.forced);
    const baf = sum1(nf.map((r) => r.bear)); const retBear = sum1(ret.map((r) => r.bear));
    const tier = (t) => cnt(s, (r) => r.soft && r.bear_tier === t);
    const needSoft = sz[b].soft_needed;
    const r = { book: b, region: reg, new_book: isNew ? 'Yes' : '', fy27_hierarchies: N, fy27_accounts: s.reduce((a, x) => a + x.accounts, 0),
      forced_segment: cnt(s, (x) => x.forced_segment), forced_geography: cnt(s, (x) => x.forced_geography), forced_quebec: cnt(s, (x) => x.forced_quebec), forced_total: forcedN,
      forced_pct: N ? forcedN / N : 0, hard_gt: cnt(s, (x) => x.hard_gt), hard_fp: cnt(s, (x) => x.hard_fp), hard_total: cnt(s, (x) => x.hard),
      fy27_bear: sum1(s.map((x) => x.bear)), fy27_bear_total: sum1(s.map((x) => x.bear_total)), quebec_parent_excluded: cnt(s, (x) => !x.in_balance), bear_after_forced: baf,
      region_target_bear: tgt, region_target_bear_alt: KEY(b) in regTargetAlt ? regTargetAlt[KEY(b)] : NaN, band_low: lo, band_high: hi,
      pool_before_release: cnt(s, (x) => !x.hard && !x.forced), bear_after_forced_vs_target: truthy(tgt) ? baf / tgt - 1 : NaN,
      fy27_customers: cnt(s, (x) => x.customer), customers_after_forced: cnt(nf, (x) => x.cust_bal),
      retained_required: sz[b].req, soft_needed: needSoft, eligible_pool_non_qc: f.pool_non_qc, eligible_pool_qc: f.pool_qc,
      soft_placed: f.placed, soft_placed_non_qc: f.placed_non_qc, soft_placed_qc: f.placed_qc, every_nth: f.n_step === f.n_step ? pyRound(f.n_step, 2) : '',
      soft_low: tier('Low'), soft_mid: tier('Mid'), soft_high: tier('High'), soft_customers: cnt(s, (x) => x.soft && x.customer), soft_prospects: cnt(s, (x) => x.soft && !x.customer),
      soft_geo_aligned: cnt(s, (x) => x.soft && x.geo_aligned), soft_geo_not: cnt(s, (x) => x.soft && !x.geo_aligned), released: cnt(s, (x) => x.release),
      retained_hier: ret.length, retained_pct: N ? ret.length / N : NaN, max_disruption_pct: N ? (N - ret.length) / N : NaN,
      retained_bear: retBear, retained_bear_vs_target: truthy(tgt) ? retBear / tgt - 1 : NaN, bear_gap_for_fullcast: tgt - retBear,
      unlocked_bear_available: sum1(s.filter((x) => !x.locked && !x.forced).map((x) => x.bear)), retained_customers: cnt(ret, (x) => x.cust_bal),
      retained_geo_aligned_pct: ret.length ? cnt(ret, (x) => x.geo_aligned) / ret.length : NaN,
      free_room: P.disruption_cap * N - forcedN, free_room_pct: N ? (P.disruption_cap * N - forcedN) / N : NaN,
      pool_vs_need: needSoft ? (f.pool_non_qc + f.pool_qc) / needSoft : NaN, cust_target: ctgt };
    if (VERT) Object.assign(r, { book_vertical: (BOOK_CELLS[b] || {}).vertical || '', cell: KEY(b), soft_vert_aligned: cnt(s, (x) => x.soft && x.vert_aligned), left_out_hierarchies: cnt(s, (x) => x.no_vert), left_out_hard_locked: cnt(s, (x) => x.no_vert && x.hard) });
    S.push(r);
  }
  const bsN = S.filter((r) => r.fy27_hierarchies > 0); const avgRet = bsN.reduce((a, r) => a + r.retained_customers, 0) / bsN.length;
  for (const r of S) r.retained_cust_vs_avg = r.fy27_hierarchies > 0 ? r.retained_customers / avgRet - 1 : NaN;
  // ---------------- data flags ----------------
  const parentBook = new Map(); for (const r of h) parentBook.set(r.hierarchy_id, r.book);
  const acc = m; // wrapper rows
  for (const x of acc) { x.parent_book = parentBook.get(x.uid); x.is_orphan = x.parent_book === undefined; x.child_other_book = !x.is_orphan && x.r['child/parent'] === 'Child' && x.r['Book: Name'] !== x.parent_book; }
  const stc = ['Account Book Status - NEW', 'Account Book Status'].filter((k) => dfCols.has(k)); if (stc.length !== 1) throw new Error('STOP: expected one Account Book Status column, found ' + stc);
  for (const x of acc) x.overcarve = x.r[stc[0]].startsWith('Secondary');
  const byBook = (rows, f = () => true) => { const o = new Map(); for (const x of rows) if (f(x)) o.set(x.r['Book: Name'], (o.get(x.r['Book: Name']) || 0) + 1); return o; };
  const cob = byBook(acc, (x) => x.child_other_book), ovc = byBook(acc, (x) => x.overcarve), orp = byBook(acc, (x) => x.is_orphan);
  const parentRow = new Map(); for (const x of m) if (x.r['child/parent'] === 'Parent' && !parentRow.has(x.uid)) parentRow.set(x.uid, x);
  const childHl = new Set(); for (const x of m) if (x.r['child/parent'] === 'Child' && (x.gt || x.fp)) childHl.add(x.uid);
  const childOnly = new Map(); for (const u of childHl) { const p = parentRow.get(u); if (p && !(p.gt || p.fp)) childOnly.set(p.r['Book: Name'], (childOnly.get(p.r['Book: Name']) || 0) + 1); }
  const hon = new Map(); for (const r of h) hon.set(r.hierarchy_id, r.hard_gt);
  for (const x of acc) { x.seg_fail_a = !segv.includes(x.r['Carving Account Book Segment (Account Id)']); x.cty_fail_a = x.r.billing_country !== P.country; x.hier_honored = hon.get(x.uid) || false; }
  const lcf = new Map(); for (const x of acc) if (x.lock_text !== '' && x.hier_honored && (x.seg_fail_a || x.cty_fail_a) && x.parent_book !== undefined) lcf.set(x.parent_book, (lcf.get(x.parent_book) || 0) + 1);
  for (const r of S) { r.data_children_other_book = cob.get(r.book) || 0; r.data_overcarve_rows = ovc.get(r.book) || 0; r.data_orphan_children = orp.get(r.book) || 0; r.data_child_hardlock_without_parent = childOnly.get(r.book) || 0; r.data_locked_children_failing = lcf.get(r.book) || 0; }
  // ---------------- flags ----------------
  for (const r of S) {
    const o = {}; const N = r.fy27_hierarchies; const sb = hByBook.get(r.book) || [];
    if (r.new_book === 'Yes') o.new_book_allocations = 'Empty book: filled only by moves out of other books; expected to land under the BEAR band';
    const big = sb.filter((x) => x.hard_gt && x.bear > P.big_hier_pct * Math.max(r.fy27_bear, 1));
    if (big.length) o.gt_account_size = `${big.length} locked hierarchy over ${Math.trunc(P.big_hier_pct * 100)}% of book BEAR (${comma0(Math.max(...big.map((x) => x.bear)))}); disruption wins, band may be unreachable`;
    const risks = [];
    if (N) {
      if (r.forced_pct > P.forced_pct_flag) risks.push(`forced ${fmtPct(r.forced_pct)}`);
      if (r.free_room_pct < P.free_room_flag) risks.push(`free room ${fmtPct(r.free_room_pct)} of N`);
      if (r.pool_vs_need === r.pool_vs_need && r.pool_vs_need < P.pool_ratio_flag) risks.push(`pool ${f2(r.pool_vs_need)}x need`);
      if (r.soft_placed < r.soft_needed) risks.push(`soft locks short by ${r.soft_needed - r.soft_placed}`);
      if (r.max_disruption_pct > P.disruption_cap + 1e-9) risks.push(`max disruption ${fmtPct(r.max_disruption_pct)} above cap`);
    }
    if (risks.length) o.disruption_limit_risk = risks.join('; ');
    const be = [];
    if (N && r.region_target_bear === r.region_target_bear) {
      if (r.retained_bear > r.band_high) be.push('retained BEAR above band top (Fullcast cannot fix by adding)');
      for (const [edge, nm] of [[r.band_low, 'band bottom'], [r.band_high, 'band top']]) if (edge && Math.abs(r.retained_bear - edge) / edge < P.edge_pct) be.push(`retained BEAR within 1% of ${nm}`);
      const ri = relInfo[r.book];
      if (ri && ri[0] > 0) be.push(`over band by ${comma0(ri[0])} BEAR after forced moves; released ${ri[1]} largest (limit ${ri[3]}), covered ${comma0(ri[2])}` + (ri[2] >= ri[0] ? '' : ' - not fully reachable'));
    }
    if (N && r.retained_cust_vs_avg === r.retained_cust_vs_avg && Math.abs(r.retained_cust_vs_avg) > P.cust_dev_flag) be.push(`retained customers ${fmtPct(r.retained_cust_vs_avg, true)} vs avg`);
    if (be.length) o.bear_customer_edge = be.join('; ');
    const d = [];
    if (r.data_children_other_book) d.push(`${r.data_children_other_book} children in a different book than parent`);
    if (r.data_overcarve_rows) d.push(`${r.data_overcarve_rows} Secondary: Overcarve rows`);
    if (r.data_orphan_children) d.push(`${r.data_orphan_children} children with parent outside ${label} books`);
    if (r.data_child_hardlock_without_parent) d.push(`${r.data_child_hardlock_without_parent} hierarchies locked by a child flag only`);
    const nMixed = cnt(sb, (x) => x.has_quebec && !x.parent_qc); if (nMixed) d.push(`${nMixed} hierarchies with a Quebec child but non-Quebec parent counted in full (follow the parent)`);
    if (VERT) { const lo_ = cnt(sb, (x) => x.no_vert), loh = cnt(sb, (x) => x.no_vert && x.hard);
      if (lo_) d.push(`${lo_} hierarchies with no vertical (column M not Transportation, Construction or Field Services): excluded from soft lock (parking lot, needs review)`);
      if (loh) d.push(`${loh} of them hard-locked (no vertical): lock honored`); }
    if (r.quebec_parent_excluded) d.push(`${r.quebec_parent_excluded} Quebec-parent hierarchies excluded from balance`);
    const nnh = cnt(sb, (x) => x.lock_not_honored); if (nnh) d.push(`${nnh} hierarchies with a lock not honored (parent fails segment or country; goes through the normal carve)`);
    if (r.data_locked_children_failing) d.push(`${r.data_locked_children_failing} locked children fail segment or country but stay with their locked family`);
    if (!(r.book in BOOK_INDEX)) d.push('book not in Book Index');
    if (d.length) o.data_flags = d.join('; ');
    for (const k of ['new_book_allocations', 'gt_account_size', 'disruption_limit_risk', 'bear_customer_edge', 'data_flags']) r['flag_' + k] = o[k] || '';
    r.flag_count = ['new_book_allocations', 'gt_account_size', 'disruption_limit_risk', 'bear_customer_edge', 'data_flags'].filter((k) => r['flag_' + k] !== '').length;
  }
  const BS_COLS = [['book','s'],['region','s'],['new_book','s'],['fy27_hierarchies','i'],['fy27_accounts','i'],['forced_segment','i'],['forced_geography','i'],['forced_quebec','i'],['forced_total','i'],['forced_pct','f'],['hard_gt','i'],['hard_fp','i'],['hard_total','i'],['fy27_bear','f'],['fy27_bear_total','f'],['quebec_parent_excluded','i'],['bear_after_forced','f'],['region_target_bear','f'],['region_target_bear_alt','f'],['band_low','f'],['band_high','f'],['pool_before_release','i'],['bear_after_forced_vs_target','f'],['fy27_customers','i'],['customers_after_forced','i'],['retained_required','i'],['soft_needed','i'],['eligible_pool_non_qc','i'],['eligible_pool_qc','i'],['soft_placed','i'],['soft_placed_non_qc','i'],['soft_placed_qc','i'],['every_nth','o'],['soft_low','i'],['soft_mid','i'],['soft_high','i'],['soft_customers','i'],['soft_prospects','i'],['soft_geo_aligned','i'],['soft_geo_not','i'],['released','i'],['retained_hier','i'],['retained_pct','f'],['max_disruption_pct','f'],['retained_bear','f'],['retained_bear_vs_target','f'],['bear_gap_for_fullcast','f'],['unlocked_bear_available','f'],['retained_customers','i'],['retained_geo_aligned_pct','f'],['free_room','f'],['free_room_pct','f'],['pool_vs_need','f'],['cust_target','f']]
    .concat(VERT ? [['book_vertical','s'],['cell','s'],['soft_vert_aligned','i'],['left_out_hierarchies','i'],['left_out_hard_locked','i']] : [])
    .concat([['retained_cust_vs_avg','f'],['data_children_other_book','i'],['data_overcarve_rows','i'],['data_orphan_children','i'],['data_child_hardlock_without_parent','i'],['data_locked_children_failing','i'],['flag_new_book_allocations','s'],['flag_gt_account_size','s'],['flag_disruption_limit_risk','s'],['flag_bear_customer_edge','s'],['flag_data_flags','s'],['flag_count','i']]);
  // forced_pct is int-typed only when every book is empty; keep float
  out['book_summary.csv'] = toCsv(BS_COLS, S);
  // ---------------- account makeup ----------------
  const hh = new Map(); for (const r of h) hh.set(r.hierarchy_id, r);
  const accRows = [];
  for (const x of acc) {
    const hr = hh.get(x.uid); x.hier_status = hr ? hr.final_status : undefined; x.hier_reason = hr ? hr.reason_code : undefined; x.locked = hr ? hr.locked : false;
    x.book_after_locks = x.locked ? x.parent_book : ''; x.family_lock_reason = x.locked ? x.hier_reason : '';
    const nhr = hr ? hr.nh_reason : ''; const cfail = x.seg_fail_a && x.cty_fail_a ? 'segment and country' : x.seg_fail_a ? 'segment' : x.cty_fail_a ? 'country' : '';
    x.lock_honored = x.lock_text === '' ? '' : nhr !== '' ? 'No: ' + nhr : cfail !== '' ? (ACCT ? `No: the account fails the ${cfail} check (excluded and flagged in Split hierarchies)` : `Yes, but the account fails the ${cfail} check (stays with its locked family)`) : 'Yes';
    x.after_stage = x.is_orphan ? `Not in scope: parent outside ${label} books` : x.locked ? (x.r['Book: Name'] === x.parent_book ? 'Stays (locked)' : "Joins parent's book (locked)") : x.hier_status.startsWith('Forced') ? 'Leaves (forced)' : 'Unlocked (Fullcast decides)';
    accRows.push({ account_id: x.r['Account: ID'], hierarchy_id: x.uid, role: x.r['child/parent'], fy27_book: x.r['Book: Name'], billing_state: x.r.billing_state, billing_country: x.r.billing_country, fy28_segment: x.r['Carving Account Book Segment (Account Id)'],
      account_bear: x.r.bear_acct, hierarchy_bear: x.r.bear_hier, active_acv_usd: x.r.acv, hierarchy_outcome: x.hier_status ?? '', reason_code: x.hier_reason ?? '', book_after_locks: x.book_after_locks ?? '', account_outcome: x.after_stage,
      account_lock_reason: x.lock_text, family_lock_reason: x.family_lock_reason, lock_honored: x.lock_honored, customer: (hh.get(x.uid) || {}).customer ? 'Customer' : 'Prospect' });
  }
  out['account_makeup.csv'] = toCsv([['account_id','s'],['hierarchy_id','s'],['role','s'],['fy27_book','s'],['billing_state','s'],['billing_country','s'],['fy28_segment','s'],['account_bear','f'],['hierarchy_bear','f'],['active_acv_usd','f'],['hierarchy_outcome','s'],['reason_code','s'],['book_after_locks','s'],['account_outcome','s'],['account_lock_reason','s'],['family_lock_reason','s'],['lock_honored','s'],['customer','s']], accRows);
  // ---------------- hierarchy trace ----------------
  let tr = h.map((r) => ({ hierarchy_id: r.hierarchy_id, fy27_book: r.book, region: r.region, accounts: r.accounts, bear: r.bear, bear_total: r.bear_total, in_balance: r.in_balance ? 'Yes' : 'No: Quebec parent', customer: r.customer ? 'Customer' : 'Prospect',
    acct_geo: r.acct_geo, geo_aligned: r.geo_aligned ? 'Yes' : 'No', has_quebec: r.has_quebec ? 'Yes' : '', bear_tier: r.bear_tier, fy28_segment: r.fy28_segment, country: r.country,
    step3_forced: r.forced_segment ? 'Yes: FY28 segment' : r.forced_geography ? 'Yes: FY28 country' : r.forced_quebec ? 'Yes: Quebec placement' : 'No', step4_hard_lock: r.hard_gt ? 'Hard lock' : r.hard_fp ? 'FP' : 'No',
    gt_overrides_segment_country: '', step5_release: r.release ? 'Released' : '', step7_soft_lock: r.soft ? 'Soft lock' : '', soft_source: r.soft_source, final_outcome: r.final_status, reason_code: r.reason_code, final_book_if_locked: r.final_book_if_locked,
    family_lock_reason: r.locked ? r.reason_code : '', lock_not_honored: r.lock_not_honored ? 'Yes: ' + r.nh_reason : '', vertical: r.vertical, vert_raw: r.vert_raw, cell: r.cell, vert_aligned_txt: r.vert_aligned ? 'Yes' : 'No', no_vertical: r.no_vert ? 'Yes' : '' }));
  tr = stableSortBy(stableSortBy(tr, (x) => -x.bear), (x) => x.fy27_book);   // ascending book, descending bear (pandas multi-key sort)
  out['hierarchy_trace.csv'] = toCsv([['hierarchy_id','s'],['fy27_book','s'],['region','s'],['accounts','i'],['bear','f'],['bear_total','f'],['in_balance','s'],['customer','s'],['acct_geo','s'],['geo_aligned','s'],['has_quebec','s'],['bear_tier','s'],['fy28_segment','s'],['country','s'],['step3_forced','s'],['step4_hard_lock','s'],['gt_overrides_segment_country','s'],['step5_release','s'],['step7_soft_lock','s'],['soft_source','s'],['final_outcome','s'],['reason_code','s'],['final_book_if_locked','s'],['family_lock_reason','s'],['lock_not_honored','s']]
    .concat(VERT ? [['vertical','s'],['vert_raw','s'],['cell','s'],['vert_aligned_txt','s'],['no_vertical','s']] : []), tr);
  // ---------------- lock upload ----------------
  const mixed = new Set(h.filter((r) => r.has_quebec && !r.parent_qc).map((r) => r.hierarchy_id));
  let lk = acc.filter((x) => x.locked && (ACCT ? x._pass : true)).map((x) => ({ account_id: x.r['Account: ID'], book_node: x.parent_book, lock_type: { 'Hard lock': 'Hard', 'Hard lock: GT': 'Hard', 'Hard lock: FP': 'Hard', 'Soft lock': 'Soft' }[x.hier_status] ?? '',
    account_lock_reason: x.lock_text, family_lock_reason: x.hier_reason, ultimate_parent_id: x.r['Account: Ult Parent ID'], is_ultimate_parent: x.r['Account: ID'] === x.r['Account: Ult Parent ID'] ? 'Yes' : 'No', mixed_hierarchy: mixed.has(x.r['Account: Ult Parent ID']) ? 'Yes' : '', lock_honored: x.lock_honored }));
  lk = stableSortBy(stableSortBy(lk, (x) => x.lock_type), (x) => x.book_node);
  const LOCK_COLS = [['account_id','s'],['book_node','s'],['lock_type','s'],['account_lock_reason','s'],['family_lock_reason','s'],['ultimate_parent_id','s'],['is_ultimate_parent','s'],['mixed_hierarchy','s'],['lock_honored','s']];
  const lockRows = lk.map((x) => ({ ...x, segment: segKey, iteration, iteration_date: today }));
  out['fullcast_lock_upload.csv'] = toCsv(LOCK_COLS.concat([['segment','s'],['iteration','s'],['iteration_date','s']]), lockRows);
  if (iteration) out[`${segKey}_${iteration}_fullcast_lock_upload.csv`] = out['fullcast_lock_upload.csv'];
  out['mixed_hierarchies_flagged.csv'] = toCsv([['hierarchy_id','s'],['book','s'],['accounts','i'],['bear_total','f']], [...mixed].sort().map((u) => { const r = hh.get(u); return { hierarchy_id: u, book: r.book, accounts: r.accounts, bear_total: r.bear_total }; }));
  // ---------------- lock review ----------------
  const LR = []; const df_lk = df.map((r) => c.lockText(r)); const inSeg = df.map((r) => bf.test(r['Book: Name']));
  const lr = (rows, finding, detail) => { for (const [r, i] of rows) LR.push({ account_id: r['Account: ID'], hierarchy_id: r['Account: Ult Parent ID'], role: r['child/parent'], current_book: r['Book: Name'], billing_country: r.billing_country, fy28_segment: r['Carving Account Book Segment (Account Id)'], lock_text: df_lk[i], finding, detail: typeof detail === 'string' ? detail : detail(r) }); };
  const all = df.map((r, i) => [r, i]); const hhIdx = (f) => new Set(h.filter(f).map((r) => r.hierarchy_id));
  const nhSet = hhIdx((r) => r.lock_not_honored), hardSet = hhIdx((r) => r.hard), hardNoVert = hhIdx((r) => r.hard && r.no_vert);
  lr(all.filter(([r, i]) => inSeg[i] && df_lk[i] !== '' && nhSet.has(r['Account: Ult Parent ID'])), 'Lock not honored', (r) => hh.get(r['Account: Ult Parent ID']).nh_reason + '; whole hierarchy goes through the normal carve');
  lr(all.filter(([r, i]) => inSeg[i] && df_lk[i] !== '' && hardSet.has(r['Account: Ult Parent ID']) && (!segv.includes(r['Carving Account Book Segment (Account Id)']) || r.billing_country !== P.country)),
    ACCT ? 'Locked account fails segment or country (excluded from the family lock)' : 'Locked account fails segment or country (hierarchy lock honored)', ACCT ? 'excluded: not locked, not counted, flagged in Split hierarchies' : 'stays with its locked family in the parent\'s book');
  lr(all.filter(([r, i]) => !inSeg[i] && df_lk[i] !== ''), "Data gap: lock on an account in a book outside this segment's books", 'not honored and kept out of the lock file; current book shown');
  const orphIds = new Set(acc.filter((x) => x.is_orphan && x.lock_text !== '').map((x) => x.r['Account: ID']));
  lr(all.filter(([r]) => orphIds.has(r['Account: ID'])), "Data gap: locked account whose parent is outside this segment's books", 'hierarchy not placed; left for Fullcast');
  for (const col of SEG.other_lock_columns || []) lr(all.filter(([r, i]) => { const t = T(r[col.trim()]); return df_lk[i] !== '' && t !== '' && t !== '0'; }), `Conflict: also locked in ${col}`, 'resolve by hand; this run does not decide between segments');
  if (VERT) lr(all.filter(([r, i]) => inSeg[i] && df_lk[i] !== '' && hardNoVert.has(r['Account: Ult Parent ID'])), 'Hard locked, no vertical (left-out hierarchy)', 'lock honored; the hierarchy has no vertical so it is never soft-locked (parking lot, needs review)');
  const mbIds = new Set(acc.filter((x) => x.hier_honored && x.child_other_book && (ACCT ? x._pass : true)).map((x) => x.r['Account: ID']));
  lr(all.filter(([r]) => mbIds.has(r['Account: ID'])), 'Member of a locked hierarchy sits in a different book', "hierarchy goes to the parent's book");
  out['lock_review.csv'] = toCsv(['account_id','hierarchy_id','role','current_book','billing_country','fy28_segment','lock_text','finding','detail'].map((k) => [k, 's']), LR);
  // ---------------- data gaps ----------------
  const hc = [...HARD.columns]; const dg = dataGaps(df, m, P, BOOK_INDEX, hc); out['data_gaps.csv'] = dg.gaps; out['data_gap_rows.csv'] = dg.gapRows;
  // ---------------- engine ----------------
  const unitSet = new Set(h.map((r) => r.hierarchy_id)); const AG = {}; const AV = {};
  const seen = new Set(); const agsrc = [];
  for (const r of df) { if (r._pass && unitSet.has(r._unit) && !seen.has(r['Account: ID'])) { seen.add(r['Account: ID']); agsrc.push(r); } }
  const agk = (arr, keyf) => { const g = new Map(); for (const r of arr) { const k = r._unit + '\u0000' + keyf(r); g.set(k, (g.get(k) || 0) + 1); } return [...g.entries()].sort((a, b) => (a[0] < b[0] ? -1 : 1)); };
  for (const [k, n] of agk(agsrc, (r) => r['FY27 Global Geography Segment'])) { const [u, g] = k.split('\u0000'); (AG[u] ??= {})[g] = n; }
  if (VERT) for (const [k, n] of agk(agsrc, (r) => T(r[VERT.source_column]))) { const [u, g] = k.split('\u0000'); (AV[u] ??= {})[g] = n; }
  const epSettings = { ...(SEG.engine_method || {}), ...(SEG.priorities || {}), ...EPO };
  const [pl, es, diag, ep] = runEngine(h, inc, BOOK_INDEX, KEY, VERT, REGIONS, P, epSettings, AG, AV);
  out['engine_placement.csv'] = toCsv(PLACEMENT_COLS, pl); out['engine_book_summary.csv'] = toCsv(ENGINE_SUMMARY_COLS, es);
  const plById = new Map(); for (const r of pl) if (!plById.has(r.hierarchy_id)) plById.set(r.hierarchy_id, r);
  let ap = [];
  if (ACCT) {
    const okf = new Set(h.filter((r) => !(r.seg_fail || r.cty_fail)).map((r) => r.hierarchy_id)); const seenA = new Set(); const bk = []; for (const r of df) if (!seenA.has(r['Account: ID'])) { seenA.add(r['Account: ID']); bk.push(r); }
    const inb = (r) => bf.test(r['Book: Name']) && !(SEG.exclude_books || []).includes(r['Book: Name']);
    for (const r of bk) if (okf.has(r._unit) && r._pass) ap.push({ account_id: r['Account: ID'], hierarchy_id: r._unit, role: r['child/parent'], fy27_book: r['Book: Name'], account_bear: r.bear_acct, source: inb(r) ? 'In-segment' : 'Family member outside the books (passes)' });
    for (const x of acc) if (!okf.has(x.uid)) ap.push({ account_id: x.r['Account: ID'], hierarchy_id: x.uid, role: x.r['child/parent'], fy27_book: x.r['Book: Name'], account_bear: x.r.bear_acct, source: 'In-segment (parent fails; family leaves)' });
    const seenI = new Set(); for (const x of inc) { if (seenI.has(x.r['Account: ID'])) continue; seenI.add(x.r['Account: ID']); ap.push({ account_id: x.r['Account: ID'], hierarchy_id: x.uid, role: x.r['child/parent'], fy27_book: x.r['Book: Name'], account_bear: x.bear, source: 'Incoming' }); }
  } else for (const x of acc) ap.push({ account_id: x.r['Account: ID'], hierarchy_id: x.uid, role: x.r['child/parent'], fy27_book: x.r['Book: Name'], account_bear: x.r.bear_acct, source: '' });
  for (const r of ap) { const p = plById.get(r.hierarchy_id); r.proposed_book = p ? p.proposed_book : ''; r.outcome = p ? p.outcome : "Not in scope: parent outside this segment's books"; }
  out['engine_account_placement.csv'] = toCsv([['account_id','s'],['hierarchy_id','s'],['role','s'],['fy27_book','s'],['account_bear','f'],['source','s'],['proposed_book','s'],['outcome','s']], ap);
  if (ACCT) {
    const src = new Map(); for (const r of h) if (!(r.seg_fail || r.cty_fail)) src.set(r.hierarchy_id, 'In-segment family'); for (const x of inc) src.set(x.uid, 'Incoming family');
    const seenF = new Set(); const f = []; for (const r of df) { if (seenF.has(r['Account: ID'])) continue; seenF.add(r['Account: ID']); if (src.has(r['Account: Ult Parent ID']) && !r._pass) f.push(r); }
    const pf = new Map(); for (const r of df) if (r['child/parent'] === 'Parent' && !pf.has(r['Account: Ult Parent ID'])) pf.set(r['Account: Ult Parent ID'], r);
    const prs = (u) => { const p = pf.get(u); if (!p) return ''; const pt = segv.includes(p['Carving Account Book Segment (Account Id)']), pc = p.billing_country === P.country; return !pt && !pc ? 'Parent fails FY28 segment and billing country' : !pt ? 'Parent fails FY28 segment' : !pc ? 'Parent fails billing country' : ''; };
    const inbooks = (r) => (bf.test(r['Book: Name']) && !(SEG.exclude_books || []).includes(r['Book: Name']) ? 'Yes' : 'No');
    const rows = f.map((r) => { const sf = !segv.includes(r['Carving Account Book Segment (Account Id)']), cf = r.billing_country !== P.country;
      return { hierarchy_id: r['Account: Ult Parent ID'], account_id: r['Account: ID'], role: r['child/parent'], family_source: src.get(r['Account: Ult Parent ID']), failed_test: sf && cf ? 'FY28 segment and billing country' : sf ? 'FY28 segment' : cf ? 'Billing country' : '', fy28_segment: r['Carving Account Book Segment (Account Id)'], billing_country: r.billing_country, in_books_today: inbooks(r), current_book: r['Book: Name'], account_bear: r.bear_acct }; });
    const seenG = new Set(); for (const r of df) { if (seenG.has(r['Account: ID'])) continue; seenG.add(r['Account: ID']); if (r._unit.endsWith('|S')) rows.push({ hierarchy_id: r._unit, account_id: r['Account: ID'], role: r['child/parent'], family_source: pf.has(r['Account: Ult Parent ID']) ? 'Split from failing parent' : 'No parent in the export', failed_test: pf.has(r['Account: Ult Parent ID']) ? prs(r['Account: Ult Parent ID']) : 'Parent not in the export', fy28_segment: r['Carving Account Book Segment (Account Id)'], billing_country: r.billing_country, in_books_today: inbooks(r), current_book: r['Book: Name'], account_bear: r.bear_acct }); }
    const sorted = stableSortBy(stableSortBy(stableSortBy(rows, (x) => x.account_id), (x) => x.role), (x) => x.hierarchy_id);
    out['split_accounts.csv'] = toCsv(['hierarchy_id','account_id','role','family_source','failed_test','fy28_segment','billing_country','in_books_today','current_book'].map((k) => [k, 's']).concat([['account_bear', 'f']]), sorted);
  }
  return { out, S, h, pl, es, diag, ep, lockRows, LR };
}
