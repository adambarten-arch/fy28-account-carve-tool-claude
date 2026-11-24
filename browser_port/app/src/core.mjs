// Browser/Node entry for one carve run: Book Index check, streamed DBX load, build + engine, outputs.
import { CsvStream } from './csvstream.mjs';
import { makeDbxLoader, runBuild } from '../../build.mjs';
import { finish } from '../../outputs.mjs';
import { checkBookIndex, withUploadedIndex } from './bookindex.mjs';
import { SEGMENTS, SETTINGS_STAMP } from './settings.mjs';
import { parseCsv } from '../../csvio.mjs';

export const SEGMENT_KEYS = Object.keys(SEGMENTS);
export const segmentInfo = (key) => { const S = SEGMENTS[key]; return { key, label: S.segment_label || S.params.segment_name, params: S.params, hardLockColumns: S.hard_lock_rules.columns, hardLockValues: S.hard_lock_rules.values || null, bookFilter: S.params.book_filter, fy28Segment: S.params.fy28_segment, country: S.params.country, excludeBooks: S.exclude_books || [], quebecBooks: S.params.quebec_books || [], engine: S.priorities || {}, books: Object.keys(S.book_index).length, hasCells: !!S.book_cells, hasVerticals: !!S.verticals, quebecToken: S.params.quebec_book_token || '', stamp: SETTINGS_STAMP[key] }; };

// UI field -> run setting. Only fields the intake offers; anything else is not accepted.
const TOLERANCE_KEYS = ['disruption_cap', 'retained_target', 'bear_band', 'fam_band', 'w_bear', 'w_fam', 'geo_align_goal', 'vert_align_goal', 'align_basis'];
// The engine gates trades on the goal pair for the chosen basis: geo_align_goal / vert_align_goal for Accounts, the _fam pair for Customer families (default).
// The intake shows one goal per direction, so it is sent as the pair that matches the basis; otherwise a goal typed under the default basis would be ignored.
export const toSets = (tol) => { const fam = !/^acc/i.test(String((tol || {}).align_basis ?? 'families').trim()); return Object.entries(tol || {}).filter(([k, v]) => TOLERANCE_KEYS.includes(k) && v !== undefined && v !== null && String(v).trim() !== '').map(([k, v]) => `${fam && (k === 'geo_align_goal' || k === 'vert_align_goal') ? k + '_fam' : k}=${String(v).trim()}`); };

async function streamDbx(source, loader, parser, onBytes) {
  const td = new TextDecoder('utf-8'); let first = true;
  for await (const chunk of source) {
    let text = typeof chunk === 'string' ? chunk : td.decode(chunk, { stream: true });
    if (first) { text = text.replace(/^﻿/, ''); first = false; }
    if (onBytes) onBytes(typeof chunk === 'string' ? chunk.length : chunk.byteLength);
    parser.push(text);
  }
  parser.push(td.decode()); parser.end();
}

export async function runCarve(o) {
  const { segKey, bookIndexText, bookIndexName = '', dbxSource, dbxName = '', dbxBytes = 0, tolerances = {}, hardLockColumn = '', iteration = 'run1', today, notes = '', allowDifferentBookIndex = false, filters = null, onProgress = () => {} } = o;
  if (!(segKey in SEGMENTS)) throw new Error('STOP: unknown segment ' + segKey);
  let SEG = JSON.parse(JSON.stringify(SEGMENTS[segKey]));
  const overrides = [];
  if (hardLockColumn && hardLockColumn.trim() && hardLockColumn.trim() !== SEG.hard_lock_rules.columns[0].trim()) { overrides.push(`hard-lock column ${SEG.hard_lock_rules.columns[0].trim()} -> ${hardLockColumn.trim()}`); SEG.hard_lock_rules.columns = [hardLockColumn.trim()]; }
  const filterChanges = [];
  if (filters) {
    const P0 = SEG.params; const same = (a, b) => JSON.stringify(a) === JSON.stringify(b); const list = (v) => (Array.isArray(v) ? v.map((x) => String(x).trim()).filter(Boolean) : []);
    if (typeof filters.book_filter === 'string' && filters.book_filter.trim() && filters.book_filter.trim() !== P0.book_filter) { try { new RegExp(filters.book_filter.trim()); } catch (e) { throw new Error('STOP: the book filter is not a valid pattern: ' + e.message); } filterChanges.push(`book filter ${P0.book_filter} -> ${filters.book_filter.trim()}`); P0.book_filter = filters.book_filter.trim(); }
    if (typeof filters.quebec_book_token === 'string' && filters.quebec_book_token.trim() !== (P0.quebec_book_token || '') ) { filterChanges.push(`Quebec token ${P0.quebec_book_token || ''} -> ${filters.quebec_book_token.trim()}`); P0.quebec_book_token = filters.quebec_book_token.trim(); }
    if (filters.quebec_books && !same(list(filters.quebec_books), P0.quebec_books || [])) { filterChanges.push(`Quebec books ${(P0.quebec_books || []).join(', ') || 'none'} -> ${list(filters.quebec_books).join(', ') || 'none'}`); P0.quebec_books = list(filters.quebec_books); }
    if (filters.exclude_books && !same(list(filters.exclude_books), SEG.exclude_books || [])) { filterChanges.push(`excluded books ${(SEG.exclude_books || []).join(', ') || 'none'} -> ${list(filters.exclude_books).join(', ') || 'none'}`); SEG.exclude_books = list(filters.exclude_books); }
    overrides.push(...filterChanges);
  }
  // 1. Book Mapping: Detail check (same comparison as check_book_index.py)
  onProgress({ stage: 'check', msg: 'Checking the Book Index against the bundled settings' });
  if (!bookIndexText) throw new Error('STOP: upload the Book Index CSV');
  const check = checkBookIndex(bookIndexText, SEG);
  const checkPublic = { ...check, parsed: undefined };
  if (check.result === 'problem') return { status: 'stop', reason: 'The Book Index file is not in the expected structure.', check: checkPublic };
  let bookIndexUsed = 'bundled settings (matches the uploaded file)';
  if (check.result === 'differences') {
    if (!allowDifferentBookIndex) return { status: 'gate', check: checkPublic };
    SEG = withUploadedIndex(SEG, check); bookIndexUsed = 'uploaded file (differs from the bundled settings; confirmed by the user)';
  }
  // 2. Stream the DBX (header on row 2, only the needed columns kept)
  onProgress({ stage: 'read', msg: 'Reading the DBX file' });
  let parser; const loader = makeDbxLoader(SEG, { setKeep: (k) => parser.setKeep(k) }, (n) => onProgress({ stage: 'read', rows: n }));
  parser = new CsvStream(loader.onRow); let seen = 0;
  await streamDbx(dbxSource, loader, parser, (b) => { seen += b; if (dbxBytes) onProgress({ stage: 'read', pct: Math.min(99, Math.round((seen / dbxBytes) * 100)) }); });
  const dbx = loader.finish();
  // 3. Build, engine, outputs
  onProgress({ stage: 'build', msg: `Running the carve on ${dbx.rows.length.toLocaleString()} DBX rows` });
  const sets = toSets(tolerances); if (!sets.some((s) => s.startsWith('ranking='))) { /* engine default (smallest_over_band) */ }
  const ctx = runBuild({ dbx, seg: SEG, segKey, sets, iteration, today, dbxName });
  onProgress({ stage: 'outputs', msg: 'Writing outputs' });
  const res = finish(ctx);
  const out = res.out; const stamp = SETTINGS_STAMP[segKey];
  const meta = { app: 'carve-fullcast-browser', segment: segKey, segment_label: SEG.segment_label || SEG.params.segment_name, iteration, run_date: today, dbx_file: dbxName, dbx_bytes: dbxBytes, dbx_rows: dbx.rows.length,
    book_index_file: bookIndexName, book_index_check: { result: check.result, books_in_csv: check.books_in_csv, books_in_settings: check.books_in_settings, only_in_csv: check.only_in_csv, only_in_settings: check.only_in_settings, region_differences: check.region_differences, cell_differences: check.cell_differences, new_book_differences: check.new_book_differences },
    book_index_used: bookIndexUsed, settings_version: stamp.version, settings_hash: stamp.hash, settings_note: 'Bundled settings change slightly over time; compare the settings version when comparing runs.',
    tolerances: sets, overrides, filter_changes: filterChanges, notes, params: ctx.P, engine_overrides: ctx.EPO, rules_version: ctx.P._rules_version, hard_lock_column: SEG.hard_lock_rules.columns[0].trim(), exclude_books: SEG.exclude_books || [] };
  out['run_meta.json'] = JSON.stringify(meta, null, 1) + '\n';
  const lockName = Object.keys(out).find((k) => k.endsWith('fullcast_lock_upload.csv') && k !== 'fullcast_lock_upload.csv') || 'fullcast_lock_upload.csv';
  return { status: 'done', out, meta, lockName, check: checkPublic, rows: dbx.rows.length };
}

// Automatic file check (Nov 24): reads only the DBX header row and compares the Book Mapping with the bundled settings. Counts nothing; the run does the full read.
export function precheck(o) {
  const { segKey, dbxHeaderText = null, bookIndexText = null, hardLockColumn = '', filters = null } = o;
  if (!(segKey in SEGMENTS)) throw new Error('STOP: unknown segment ' + segKey);
  const SEG = JSON.parse(JSON.stringify(SEGMENTS[segKey])); const out = { dbx: null, mapping: null, filterError: '' };
  if (filters && typeof filters.book_filter === 'string' && filters.book_filter.trim()) { try { new RegExp(filters.book_filter.trim()); SEG.params.book_filter = filters.book_filter.trim(); } catch (e) { out.filterError = 'The book filter is not a valid pattern: ' + e.message; } }
  const hl = (hardLockColumn || '').trim() || SEG.hard_lock_rules.columns[0].trim();
  if (dbxHeaderText !== null) {
    const rows = []; parseCsv(dbxHeaderText.replace(/^\uFEFF/, ''), (r) => { if (rows.length < 2) rows.push(r); });
    if (rows.length < 2) out.dbx = { problem: 'The file has no header on the second row. Use the DBX export as downloaded.' };
    else {
      const hdr = new Set(rows[1].map((c) => c.replace(/\n/g, ' ').trim()));
      if (!hdr.has('Account: ID')) out.dbx = { problem: "The second row does not look like the DBX header (no 'Account: ID' column). Check you chose the DBX export." };
      else out.dbx = { columns: hdr.size, hardLock: { column: hl, found: hdr.has(hl) }, vertical: SEG.verticals ? { column: SEG.verticals.source_column, found: hdr.has(SEG.verticals.source_column) } : null };
    }
  }
  if (bookIndexText) { const c = checkBookIndex(bookIndexText, SEG); out.mapping = { ...c, parsed: undefined }; }
  return out;
}
