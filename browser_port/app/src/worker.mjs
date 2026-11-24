import { runCarve, segmentInfo, SEGMENT_KEYS, precheck } from './core.mjs';
import { parseCsv } from '../../csvio.mjs';
const table = (text) => { const rows = []; let cols = null; parseCsv(text, (r) => { if (!cols) cols = r; else rows.push(r); }); return { cols: cols || [], rows }; };
const REVIEW = { books: 'book_summary.csv', hierarchies: 'hierarchy_trace.csv', accounts: 'account_makeup.csv', locks: 'fullcast_lock_upload.csv', mixed: 'mixed_hierarchies_flagged.csv', gaps: 'data_gaps.csv', gap_rows: 'data_gap_rows.csv', lock_review: 'lock_review.csv', engine: 'engine_book_summary.csv', left_out: 'left_out_hierarchies.csv', split: 'split_accounts.csv' };
async function* fileChunks(file) { const rd = file.stream().getReader(); for (;;) { const { done, value } = await rd.read(); if (done) break; yield value; } }
self.onmessage = async (e) => {
  const m = e.data;
  try {
    if (m.cmd === 'info') { self.postMessage({ type: 'info', segments: SEGMENT_KEYS.map(segmentInfo) }); return; }
    if (m.cmd === 'precheck') {
      const head = m.dbx ? await m.dbx.slice(0, 1048576).text() : null; const bi = m.bi ? await m.bi.text() : null;
      self.postMessage({ type: 'precheck', id: m.id, ...precheck({ segKey: m.segKey, dbxHeaderText: head, bookIndexText: bi, hardLockColumn: m.hardLockColumn, filters: m.filters }) }); return;
    }
    if (m.cmd === 'load') {
      const out = m.files; if (!out['run_meta.json']) throw new Error('This run has no run_meta.json.'); let meta = JSON.parse(out['run_meta.json']);
      if (!meta.app) {
        const P = meta.params || {}; const key = String(P.segment_name || '').toLowerCase().replace(/[^a-z0-9]+/g, '_'); if (m.segKey && key && key !== m.segKey) throw new Error('This zip is for ' + P.segment_name + ' but a different segment is selected. Change the segment and try again.');
        const inp = meta.inputs || {}; meta = { app: 'imported-python', segment: m.segKey || key, segment_label: P.segment_name || key, iteration: (m.importName || 'imported').replace(/[^A-Za-z0-9_-]/g, '-'), run_date: '', dbx_file: inp.dbx_file || '(not recorded)', dbx_bytes: 0, dbx_rows: 0, book_index_file: '(not recorded)', book_index_check: { result: 'imported', books_in_csv: 0, books_in_settings: 0, only_in_csv: [], only_in_settings: [], region_differences: {}, cell_differences: {}, new_book_differences: [] }, book_index_used: 'not recorded (imported run)', settings_version: 'Python run', settings_hash: String(inp.settings_sha256 || '').slice(0, 10), tolerances: inp.overrides || [], overrides: [], notes: 'Imported from a Python run folder; the run was not made in this page.', params: P, rules_version: meta.rules_version || '' };
        if (out['fullcast_lock_upload.csv'] !== undefined) out[meta.segment + '_' + meta.iteration + '_fullcast_lock_upload.csv'] = out['fullcast_lock_upload.csv'];
      }
      const tables = {}; for (const [k, f] of Object.entries(REVIEW)) if (out[f] !== undefined) tables[k] = table(out[f]);
      const lockName = meta.segment + '_' + meta.iteration + '_fullcast_lock_upload.csv';
      self.postMessage({ type: 'result', status: 'done', loaded: true, files: out, meta, lockName, check: meta.book_index_check, rows: meta.dbx_rows, tables }); return;
    }
    if (m.cmd === 'run') {
      const r = await runCarve({ ...m.opts, dbxSource: fileChunks(m.dbx), dbxName: m.dbx.name, dbxBytes: m.dbx.size, onProgress: (p) => self.postMessage({ type: 'progress', ...p }) });
      if (r.status !== 'done') { self.postMessage({ type: 'result', status: r.status, check: r.check, reason: r.reason }); return; }
      self.postMessage({ type: 'progress', stage: 'tables', msg: 'Preparing the review tables' });
      const tables = {}; for (const [k, f] of Object.entries(REVIEW)) if (r.out[f] !== undefined) tables[k] = table(r.out[f]);
      self.postMessage({ type: 'result', status: 'done', files: r.out, meta: r.meta, lockName: r.lockName, check: r.check, rows: r.rows, tables });
    }
  } catch (err) { self.postMessage({ type: 'error', message: String((err && err.message) || err) }); }
};
