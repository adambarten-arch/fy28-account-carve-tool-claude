// Book Map analysis: current vs proposed book-to-cell mapping, balanced on BEAR per book.
// Cell = vertical|region (segments with a vertical test) or region. Supply and book counts follow the engine's own target arithmetic (build.mjs).
import { CsvStream } from './csvstream.mjs';
import { makeDbxLoader, runBuild } from '../../build.mjs';
import { parseCsv } from '../../csvio.mjs';
import { checkBookIndex, withUploadedIndex } from './bookindex.mjs';
import { SEGMENTS, SETTINGS_STAMP } from './settings.mjs';

export const SEGMENT_KEYS = Object.keys(SEGMENTS);
export const segmentInfo = (key) => { const S = SEGMENTS[key]; return { key, label: key.replace('_', ' ').toUpperCase(), bookFilter: S.params.book_filter, fy28Segment: S.params.fy28_segment, country: S.params.country, excludeBooks: S.exclude_books || [], hasVerticals: !!S.verticals, books: Object.keys(S.book_index).length, bearBand: S.params.bear_band, stamp: SETTINGS_STAMP[key], adjacency: (S.priorities && S.priorities.adjacency) || null }; };

const _n = (s) => (s || '').replace(/\n/g, ' ').replace(/\s+/g, ' ').trim();
export function readTypes(text) { // book -> {type, ae} from any Book Index layout
  const rows = []; parseCsv(text.replace(/^﻿/, ''), (r) => rows.push(r));
  const hi = rows.slice(0, 40).findIndex((r) => r.some((c) => _n(c) === 'Account Book Name')); const out = new Map(); if (hi < 0) return { map: out, types: [] };
  const h = rows[hi].map((c) => _n(c).toLowerCase()); const ib = h.indexOf('account book name'); let it = h.indexOf('fy28 type'); if (it < 0) it = h.indexOf('type'); let ia = h.indexOf('fy28 ae: full name'); if (ia < 0) ia = h.indexOf('ae: full name');
  const cnt = new Map();
  for (const r of rows.slice(hi + 1)) { const b = (r[ib] || '').trim(); if (!b) continue; const type = it >= 0 ? _n(r[it]) : ''; out.set(b, { type, ae: ia >= 0 ? _n(r[ia]) : '' }); cnt.set(type, (cnt.get(type) || 0) + 1); }
  return { map: out, types: [...cnt.entries()].sort((a, b) => b[1] - a[1]) };
}

const FALLBACK = (() => { const S = SEGMENTS.cor_us; return { adj: S && S.priorities ? S.priorities.adjacency : null, from: 'COR US' }; })();
const mergedSeg = () => { const cols = new Set(), oth = new Set(); let verts = null; for (const S of Object.values(SEGMENTS)) { for (const c of S.hard_lock_rules.columns) cols.add(c); for (const c of (S.other_lock_columns || [])) oth.add(c); if (S.verticals) verts = S.verticals; } return { hard_lock_rules: { columns: [...cols] }, other_lock_columns: [...oth], verticals: verts }; };

async function streamDbx(source, loader, parser, onBytes) {
  const td = new TextDecoder('utf-8'); let first = true;
  for await (const chunk of source) { let text = typeof chunk === 'string' ? chunk : td.decode(chunk, { stream: true }); if (first) { text = text.replace(/^﻿/, ''); first = false; } if (onBytes) onBytes(typeof chunk === 'string' ? chunk.length : chunk.byteLength); parser.push(text); }
  parser.push(td.decode()); parser.end();
}

const pretty = (c) => c.replace('|', ' | ');
const pct = (v) => (v * 100).toFixed(1) + '%';
// ---- the analysis for one segment (rules documented in RULES; they come from the parked "Book Map analysis", task #70, Nov 5) ----
export function analyze(ctx, typeInfo, opt) {
  const { VERT, P, h, inc, BOOK_INDEX, KEY, REGIONS } = ctx; const G = VERT ? 'cell' : 'region';
  const minImprove = opt.minImprove, minBooks = opt.minBooksPerCell, vertShare = opt.verticalShare;
  // geo neighbour map: read from the segment settings (priorities.adjacency), never hard-coded; a fallback map is used only where the segment has none
  let adj = ctx.SEG.priorities && ctx.SEG.priorities.adjacency, adjNote = '';
  if (adj === undefined || adj === null) { adj = opt.fallbackAdjacency || {}; adjNote = opt.fallbackAdjacency ? 'This segment has no neighbor map in its settings; the ' + opt.fallbackFrom + ' map was used. Confirm it.' : 'This segment has no neighbor map in its settings, so no book changes region.'; }
  else if (!Object.keys(adj).length) adjNote = 'This segment\'s neighbor map is empty, so no book changes region.';
  // Quebec rule (MM CA, ENT CA): families whose billing state is Quebec are left out of the analysis entirely
  const qcOn = !!P.quebec_exception; const qcFam = qcOn ? h.filter((r) => !r.forced_sc && r.parent_qc) : [];
  const qcExcluded = { families: qcFam.length, bear: qcFam.reduce((t, r) => t + (r.bear_total || 0), 0) };
  const inscope = h.filter((r) => !r.forced_sc && !(qcOn && r.parent_qc) && (!VERT || r.cell !== ''));
  const hierBy = new Map(); for (const r of h) { let l = hierBy.get(r.book); if (!l) { l = []; hierBy.set(r.book, l); } l.push(r); }
  const nHier = (b) => (hierBy.get(b) || []).length;
  const books = Object.keys(BOOK_INDEX).sort(); const counted = (b) => P.include_new_books_in_target || nHier(b) > 0;
  const kw = (opt.freeKeywords || []).map((s) => s.toLowerCase()).filter(Boolean); const newSet = new Set(ctx.NEW_BOOKS || []);
  const info = (b) => typeInfo.get(b) || { type: '', ae: '' };
  // free book = FY28 New / Overcarve type (or listed new in the settings) with zero FY27 hierarchies: no owner, no accounts
  const isTypeNew = (b) => newSet.has(b) || kw.some((k) => info(b).type.toLowerCase().includes(k));
  const isFree = (b) => nHier(b) === 0 && isTypeNew(b);
  const allowOwned = new Set((opt.ownedMayMove || []).map((s) => s.trim()).filter(Boolean));
  const regionOf = (cellKey) => { if (!cellKey) return ''; const i = cellKey.indexOf('|'); return VERT ? cellKey.slice(i + 1) : cellKey; };
  const vertOf = (cellKey) => { if (!cellKey || !VERT) return ''; return cellKey.slice(0, cellKey.indexOf('|')); };
  // supply: soft (unlocked) BEAR sits where the family is (its own vertical and geography); hard-lock BEAR moves with the book; incoming families add to their cell
  const fixed = new Map(), hardBear = new Map(); const add = (m, k, v) => m.set(k, (m.get(k) || 0) + v);
  for (const r of inscope) { if (r.hard) add(hardBear, r.book, r.bear); else add(fixed, VERT ? r.cell : (REGIONS.includes(r.acct_geo) ? r.acct_geo : r.region), r.bear); }
  for (const x of inc) add(fixed, x[G], x.bear);
  const cellOf = new Map(books.map((b) => [b, KEY(b)])); const cur = new Map(cellOf);
  const cellSet = new Set([...cur.values()].filter(Boolean)); for (const [k, v] of fixed) if (v > 0) cellSet.add(k); const cells = [...cellSet].sort();
  const stats = (co) => {
    const cnt = new Map(cells.map((c) => [c, 0])), sup = new Map(cells.map((c) => [c, fixed.get(c) || 0]));
    for (const b of books) { const c = co.get(b); if (counted(b) && cnt.has(c)) cnt.set(c, cnt.get(c) + 1); if (sup.has(c)) sup.set(c, sup.get(c) + (hardBear.get(b) || 0)); }
    let ts = 0, tb = 0; for (const c of cells) { ts += sup.get(c); tb += cnt.get(c); } const avg = tb ? ts / tb : 0;
    let unc = 0, max = 0, loss = 0, outside = 0; const per = new Map();
    for (const c of cells) { const n = cnt.get(c), s = sup.get(c); if (n > 0) { const gap = avg ? (s / n) / avg - 1 : 0; per.set(c, { n, s, avg: s / n, gap }); loss += n * gap * gap; if (Math.abs(gap) > max) max = Math.abs(gap); if (Math.abs(gap) > P.bear_band) outside += n; } else { per.set(c, { n, s, avg: NaN, gap: NaN }); if (s > 0) unc++; } }
    return { cnt, sup, avg, unc, max, loss, outside, per, ts, tb };
  };
  // a move is taken only when it improves the books-weighted squared deviation by at least the minimum (2% by default)
  const accept = (a, b) => a.unc < b.unc || (a.unc === b.unc && a.loss < b.loss * (1 - minImprove) - 1e-12);
  const lower = (a, b) => a.unc !== b.unc ? a.unc < b.unc : a.loss < b.loss;
  const before = stats(cur); const moves = [];
  // share of a book's hierarchies (by count) and BEAR in each vertical
  const vShare = (b, v) => { const l = hierBy.get(b) || []; if (!l.length) return { n: 0, byCount: 0, byBear: 0 }; const inV = l.filter((r) => r.vertical === v); const tb = l.reduce((s, r) => s + (r.bear_total || 0), 0); return { n: l.length, byCount: inV.length / l.length, byBear: tb ? inV.reduce((s, r) => s + (r.bear_total || 0), 0) / tb : 0 }; };
  const geoOk = (from, to) => { const a = regionOf(from), z = regionOf(to); return a === z || (adj[a] || []).includes(z); };
  const vertOk = (b, to) => { if (!VERT || nHier(b) === 0) return true; return vShare(b, vertOf(to)).byCount >= vertShare - 1e-12; };
  const detail = (b, from, to) => { const l = hierBy.get(b) || []; const tr = regionOf(to), tv = vertOf(to), cv = vertOf(from); const acc = l.reduce((s, r) => s + (r.accounts || 0), 0);
    const inReg = l.filter((r) => r.acct_geo === tr).reduce((s, r) => s + (r.accounts || 0), 0); const cvS = VERT ? vShare(b, cv) : { byCount: NaN, byBear: NaN }, tvS = VERT ? vShare(b, tv) : { byCount: NaN, byBear: NaN };
    return { hierarchies: l.length, hardLocks: l.filter((r) => r.hard).length, curVertCount: cvS.byCount, curVertBear: cvS.byBear, tgtVertCount: tvS.byCount, tgtVertBear: tvS.byBear, acctsInTargetRegion: acc ? inReg / acc : NaN, accounts: acc }; };
  const greedy = (movable, kind) => {
    const moved = new Set(); let st = stats(cellOf);
    for (let it = 0; it < movable.length; it++) {
      let best = null;
      for (const b of movable) { if (moved.has(b)) continue; const from = cellOf.get(b); if (!from) continue; if (counted(b) && st.cnt.get(from) <= minBooks) continue;
        for (const to of cells) { if (to === from || !geoOk(from, to) || !vertOk(b, to)) continue; cellOf.set(b, to); const s2 = stats(cellOf); cellOf.set(b, from); if (accept(s2, st) && (!best || lower(s2, best.st))) best = { b, from, to, st: s2 }; } }
      if (!best) break; cellOf.set(best.b, best.to); moved.add(best.b);
      moves.push({ book: best.b, from: best.from, to: best.to, kind, worstBefore: st.max, worstAfter: best.st.max, lossBefore: st.loss, lossAfter: best.st.loss, fromGap: st.per.get(best.from).gap, toGap: st.per.get(best.to).gap, fromGapAfter: best.st.per.get(best.from).gap, toGapAfter: best.st.per.get(best.to).gap, ...detail(best.b, best.from, best.to) });
      st = best.st;
    }
    return st;
  };
  // Quebec books (name contains the segment's Quebec token, e.g. MM_PVT_NA_CA_QC_) are not available to move
  const isQc = (b) => !!P.quebec_exception && ((P.quebec_book_token && b.includes(P.quebec_book_token)) || (P.quebec_books || []).includes(b));
  const qcBooks = books.filter(isQc);
  const freeBooks = books.filter((b) => isFree(b) && !isQc(b)), ownedBooks = books.filter((b) => !isFree(b)), ownedMovable = ownedBooks.filter((b) => allowOwned.has(b) && !isQc(b));
  const afterFree = greedy(freeBooks, 'Recommended (free book)');
  const afterAll = greedy(ownedMovable, 'Informational (AE in seat)');
  const cellRows = cells.map((c) => { const a = before.per.get(c), f = afterFree.per.get(c), z = afterAll.per.get(c); return { cell: c, label: pretty(c), booksBefore: a.n, supply: a.s, avgBefore: a.avg, gapBefore: a.gap, booksAfter: f.n, avgAfter: f.avg, gapAfter: f.gap, booksAfterOwned: z.n, avgAfterOwned: z.avg, gapAfterOwned: z.gap }; });
  const split = (c) => { if (!c) return ['', '']; const i = c.indexOf('|'); return VERT ? [c.slice(0, i), c.slice(i + 1)] : ['', c]; };
  const mv = new Map(moves.map((m) => [m.book, m]));
  const bookRows = books.map((b) => { const m = mv.get(b); const [cv, cr] = split(cur.get(b)); const pc = m ? m.to : cur.get(b); const [pv, pr] = split(pc); const i = info(b);
    const why = (m ? `Cell ${pretty(m.from)} is ${pct(m.fromGap)} vs segment average; ${pretty(m.to)} is ${pct(m.toGap)}. After the move: ${pct(m.fromGapAfter)} and ${pct(m.toGapAfter)}; worst cell gap ${pct(m.worstBefore)} to ${pct(m.worstAfter)}.` : '');
    return { book: b, type: i.type, ae: i.ae, free: isFree(b) && !isQc(b), qc: isQc(b), hierarchies: nHier(b), curVertical: cv, curRegion: cr, propVertical: pv, propRegion: pr, change: m ? m.kind : '', reason: why }; });
  const worst = (st) => { let w = null; for (const [c, v] of st.per) if (v.n && (!w || Math.abs(v.gap) > Math.abs(w.gap))) w = { cell: pretty(c), gap: v.gap, books: v.n }; return w; };
  const emptyTypeNew = freeBooks.filter((b) => (info(b).ae || '').trim() !== '').length;
  const caveats = [
    'A move relabels the book. Most of the book\'s accounts are not in the new region (see the share of accounts already there), so Fullcast re-places them; hard locks move with the book and soft locks are re-selected on the rerun.',
    'Suggestions for the Book Index only. Nothing here changes the repository, Fullcast, locks or accounts; Adam approves any change.'];
  if (emptyTypeNew) caveats.push(`${emptyTypeNew} free book(s) have a name in the AE column. Check it is not a real owner before moving them.`);
  if (qcOn) caveats.push(`${qcExcluded.families.toLocaleString('en-US')} account families with billing state Quebec ($${Math.round(qcExcluded.bear / 1000).toLocaleString('en-US')}K BEAR) are excluded from this analysis.`);
  if (qcBooks.length) caveats.push(qcBooks.length + ' Quebec book(s) (' + qcBooks.join(', ') + ') are not available to move.');
  if (adjNote) caveats.push(adjNote);
  if (allowOwned.size) caveats.push('Books with an AE in seat cannot move, except: ' + [...allowOwned].join(', ') + '.'); else caveats.push('Books with an AE in seat cannot move.');
  return { segAvg: before.avg, totalSupply: before.ts, totalBooks: before.tb, band: P.bear_band, freeCount: freeBooks.length, ownedCount: ownedBooks.length, cells: cellRows, books: bookRows, caveats, adjacency: adj, adjacencyNote: adjNote, qcExcluded,
    moves: moves.map((m) => ({ ...m, fromLabel: pretty(m.from), toLabel: pretty(m.to) })), worstBefore: worst(before), worstAfterFree: worst(afterFree), worstAfterAll: worst(afterAll),
    outsideBefore: before.outside, outsideAfterFree: afterFree.outside, outsideAfterAll: afterAll.outside, uncoveredBefore: before.unc, uncoveredAfter: afterFree.unc, lossBefore: before.loss, lossAfterFree: afterFree.loss, includeNew: !!P.include_new_books_in_target };
}

export const RULES = [
  'A cell is vertical and region where the segment has a vertical test (COR US, MM US), otherwise the region. Each cell\'s average BEAR per book (cell supply divided by the books mapped to it, new books included as the engine does) is compared with the segment average; the worst gap is the cell furthest from it.',
  'Supply: BEAR of families that stay in the segment (parent BEAR counted once), by where the family sits (own vertical and geography), plus incoming families. Hard-lock BEAR moves with the book; soft locks are re-selected on the rerun. Families forced out of the segment or country are left out.',
  'Free books are FY28 New / Overcarve books with zero FY27 hierarchies (no owner, no accounts) and may move. Books with an AE in seat cannot move, except the books named in the exception box (blank by default; the Nov 5 outcome allowed only MM_PVT_NA_US_2202); those get informational suggestions only.',
  'Where the Quebec exception is on (MM CA, ENT CA), account families whose billing state is Quebec are excluded from the analysis: their BEAR is not in any cell supply, hard locks included.',
  'Quebec books (MM_PVT_NA_CA_QC_ and the Quebec books of any other segment with the Quebec exception on) are not available to move. They still count in their cell.',
  'Geo rule: a book may change region only to the same region or a neighbor listed in the segment settings (priorities.adjacency). The map is read from the settings, never hard-coded.',
  'Vertical rule (50%): a book with FY27 hierarchies may move only into a vertical that holds at least 50% of its own hierarchies by count. Staying in its current vertical counts only if that vertical is itself at least 50%. Empty books are not limited.',
  'Optimizer: greedy, minimizing the sum of books times squared deviation from the segment average. A move is taken only if it improves that by at least 2% (adjustable), a cell keeps at least 3 books, and each book moves at most once. Free-book moves first, then the allowed owned books.',
  'Moves change the Book Index mapping only. Nothing here places accounts or builds locks.',
];

const csvCell = (v) => { const s = v === null || v === undefined ? '' : String(v); return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
const toCsv = (cols, rows) => cols.join(',') + '\n' + rows.map((r) => r.map(csvCell).join(',')).join('\n') + '\n';

export async function runMap(o) {
  const { dbxSource, dbxName = '', dbxBytes = 0, bookIndexText, bookIndexName = '', freeKeywords = ['New', 'Overcarve'], minImprove = 0.02, minBooksPerCell = 3, verticalShare = 0.5, ownedMayMove = [], segKeys = SEGMENT_KEYS, today, onProgress = () => {} } = o;
  if (!bookIndexText) throw new Error('STOP: upload the Book Index CSV');
  onProgress({ stage: 'check', msg: 'Reading the Book Index' });
  const ti = readTypes(bookIndexText); const checks = {}; const segs = {};
  for (const k of segKeys) { const SEG = JSON.parse(JSON.stringify(SEGMENTS[k])); const c = checkBookIndex(bookIndexText, SEG); checks[k] = c; if (c.result === 'problem') segs[k] = { error: 'Book Index structure: ' + c.structure_problems.slice(0, 3).join('; ') }; else if (c.books_in_csv === 0) segs[k] = { error: `No books containing ${SEG.params.book_filter} in the Book Index` }; else segs[k] = { SEG: withUploadedIndex(SEG, c) }; }
  onProgress({ stage: 'read', msg: 'Reading the DBX file' });
  let parser; const loader = makeDbxLoader(mergedSeg(), { setKeep: (k) => parser.setKeep(k) }, (n) => onProgress({ stage: 'read', rows: n }));
  parser = new CsvStream(loader.onRow); let seen = 0;
  await streamDbx(dbxSource, loader, parser, (b) => { seen += b; if (dbxBytes) onProgress({ stage: 'read', pct: Math.min(99, Math.round((seen / dbxBytes) * 100)) }); });
  const dbx = loader.finish(); const results = {};
  let i = 0;
  for (const k of segKeys) {
    i++; const st = segs[k]; const info = segmentInfo(k);
    if (st.error) { results[k] = { key: k, label: info.label, error: st.error }; continue; }
    onProgress({ stage: 'build', msg: `${info.label}: ${i} of ${segKeys.length}`, pct: Math.round((i - 1) / segKeys.length * 100) });
    try { const ctx = runBuild({ dbx, seg: st.SEG, segKey: k, sets: [], iteration: 'map', today, dbxName }); const a = analyze(ctx, ti.map, { freeKeywords, minImprove, minBooksPerCell, verticalShare, ownedMayMove, fallbackAdjacency: FALLBACK.adj, fallbackFrom: FALLBACK.from });
      const c = checks[k]; results[k] = { key: k, label: info.label, vertical: !!st.SEG.verticals, bookFilter: info.bookFilter, fy28Segment: info.fy28Segment, country: info.country, excludeBooks: info.excludeBooks, booksInIndex: Object.keys(st.SEG.book_index).length, stamp: SETTINGS_STAMP[k], bookIndexDiffs: c.differences, bookIndexKind: c.kind, ...a };
    } catch (e) { results[k] = { key: k, label: info.label, error: String((e && e.message) || e).replace(/^STOP:\s*/, '') }; }
  }
  onProgress({ stage: 'outputs', msg: 'Writing the files' });
  const files = {}; const all = [], allc = [];
  for (const k of segKeys) { const r = results[k]; if (!r || r.error) continue;
    for (const b of r.books) all.push([r.label, b.book, b.type, b.ae, b.free ? 'Free' : 'AE in seat', b.curVertical, b.curRegion, b.propVertical, b.propRegion, b.change ? 'Yes' : 'No', b.change, b.reason]);
    for (const c of r.cells) allc.push([r.label, c.label, c.booksBefore, Math.round(c.supply), Math.round(c.avgBefore || 0), c.gapBefore, c.booksAfter, Math.round(c.avgAfter || 0), c.gapAfter, c.booksAfterOwned, c.gapAfterOwned]); }
  const mvRows = []; const nz = (v) => (v === null || v === undefined || Number.isNaN(v)) ? '' : (Math.round(v * 1000) / 10);
  for (const k of segKeys) { const r = results[k]; if (!r || r.error) continue; const tb = new Map(r.books.map((b) => [b.book, b]));
    for (const m of r.moves) { const b = tb.get(m.book) || {}; mvRows.push([r.label, m.book, b.type || '', b.ae || '', m.kind, m.fromLabel, m.toLabel, m.hierarchies, nz(m.curVertCount), nz(m.curVertBear), nz(m.tgtVertCount), nz(m.tgtVertBear), nz(m.acctsInTargetRegion), m.hardLocks, nz(m.fromGap), nz(m.fromGapAfter), nz(m.toGap), nz(m.toGapAfter), nz(m.worstBefore), nz(m.worstAfter)]); } }
  files['proposed_moves.csv'] = toCsv(['segment', 'book', 'type', 'ae', 'kind', 'from_cell', 'to_cell', 'fy27_hierarchies', 'current_vertical_pct_of_hierarchies', 'current_vertical_pct_of_bear', 'target_vertical_pct_of_hierarchies', 'target_vertical_pct_of_bear', 'accounts_already_in_target_region_pct', 'hard_lock_hierarchies', 'from_cell_gap_before_pct', 'from_cell_gap_after_pct', 'to_cell_gap_before_pct', 'to_cell_gap_after_pct', 'worst_gap_before_pct', 'worst_gap_after_pct'], mvRows);
  files['proposed_book_mapping.csv'] = toCsv(['segment', 'book', 'type', 'ae', 'free_or_owned', 'current_vertical', 'current_region', 'proposed_vertical', 'proposed_region', 'changed', 'change_kind', 'reason'], all);
  files['cell_summary.csv'] = toCsv(['segment', 'cell', 'books_current', 'bear_supply', 'avg_bear_per_book_current', 'gap_current', 'books_after_free_moves', 'avg_after_free_moves', 'gap_after_free_moves', 'books_after_all_moves', 'gap_after_all_moves'], allc);
  const meta = { app: 'book-map-analysis-browser', run_date: today, dbx_file: dbxName, dbx_bytes: dbxBytes, dbx_rows: dbx.rows.length, book_index_file: bookIndexName, free_keywords: freeKeywords, min_improvement: minImprove, min_books_per_cell: minBooksPerCell, vertical_share: verticalShare, owned_books_allowed_to_move: ownedMayMove, rules: RULES, settings: Object.fromEntries(segKeys.map((k) => [k, SETTINGS_STAMP[k]])), note: 'Bundled settings change slightly over time; the uploaded Book Index is the current mapping used for every segment.' };
  files['run_meta.json'] = JSON.stringify(meta, null, 1) + '\n';
  return { results, files, meta, types: ti.types, rows: dbx.rows.length, order: segKeys };
}
