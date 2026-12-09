// Port of check_book_index.py and book_index_cells.py (no new logic). Compares an uploaded Book Index CSV with a bundled segment settings object.
import { parseCsv } from '../../csvio.mjs';
const VERTICALS = ['Transportation', 'Construction', 'Field Services'];
const REGIONS = ['West', 'TOLA', 'Midwest', 'Northeast', 'Southeast'];
const REQUIRED = { region: 'FY28 Assigned Region (proposed)', segment: 'Book Segment', country: 'Book Country', book: 'Account Book Name', type: 'Type', vertical: 'Account Book Industry Archetype', chg_vert: 'Change: Vertical', chg_region: 'Change: Region', post: 'Post Change: Vert&Geo' };
const REQUIRED_V2 = { region: 'FY28 Assigned Region', segment: 'Book Segment', country: 'Book Country', book: 'Account Book Name', type: 'FY28 Type', vertical: 'FY28 Account Book Industry Archetype', post: 'FY28 Vert&Geo' };
const OPTIONAL_V2 = ['FY28 AE: Full Name', 'Notes', 'FY28 Manager', 'FY28 Director'];
const SEGMENT_ALIAS = { MM: 'Mid-Market', COR: 'Core' };
const IGNORED_COLUMNS = ['User Is Active', 'User SF ID', 'User Employee ID', 'User Role (Current)'];
const _n = (s) => (s || '').replace(/\n/g, ' ').replace(/\s+/g, ' ').trim();
const alias = (x) => (x in SEGMENT_ALIAS ? SEGMENT_ALIAS[x] : x);
const readRows = (text) => { const rows = []; parseCsv(text.replace(/^﻿/, ''), (r) => rows.push(r)); return rows; };
const sortedDiff = (a, b) => [...a].filter((x) => !b.has(x)).sort();

// book_index_cells.parse
export function parseCells(text, token, expectSegment, expectCountry) {
  const rows = readRows(text); const prob = [];
  const hi = rows.slice(0, 40).findIndex((r) => r.some((c) => _n(c) === 'Account Book Name'));
  if (hi < 0) return { books: {}, prob: ["cannot find the header row (a cell named 'Account Book Name') in the first 40 rows of the file"] };
  const hdr = rows[hi].map(_n); const v2 = hdr.some((c) => c.toLowerCase() === 'fy28 type'); const req = v2 ? REQUIRED_V2 : REQUIRED; const low = (s) => _n(s).toLowerCase();
  const col = {};
  for (const [k, want] of Object.entries(req)) { const idx = hdr.map((c, i) => (low(c) === low(want) ? i : -1)).filter((i) => i >= 0); if (!idx.length) prob.push(`expected column '${want}' is missing or renamed`); else if (idx.length > 1) prob.push(`expected column '${want}' appears ${idx.length} times`); else col[k] = idx[0]; }
  const reqLow = new Set(Object.values(req).map(low));
  const extra = hdr.filter((c) => c && !reqLow.has(low(c)) && !['Date', 'AE: Full Name', 'Notes'].includes(c) && !IGNORED_COLUMNS.includes(c) && !(v2 && OPTIONAL_V2.includes(c)));
  if (extra.length) prob.push(`column(s) not in the expected structure: ${JSON.stringify(extra)}`);
  if (prob.length) return { books: {}, prob };
  const books = {}; const g = (r, k) => (k in col && r.length > col[k] ? r[col[k]].trim() : '');
  for (const r of rows.slice(hi + 1)) {
    const b = g(r, 'book'); if (!b.includes(token)) continue;
    if (b in books) { prob.push(`${b}: book appears more than once`); continue; }
    const cv = g(r, 'vertical'), cr = g(r, 'region'), chv = g(r, 'chg_vert'), chr = g(r, 'chg_region'), post = g(r, 'post'), typ = _n(g(r, 'type'));
    if (expectSegment && alias(g(r, 'segment')) !== alias(expectSegment)) prob.push(`${b}: Book Segment is '${g(r, 'segment')}', expected '${expectSegment}'`);
    if (expectCountry && ![expectCountry, expectCountry + ' PVT'].includes(g(r, 'country'))) prob.push(`${b}: Book Country is '${g(r, 'country')}', expected '${expectCountry}'`);
    if (!VERTICALS.includes(cv)) prob.push(`${b}: Account Book Industry Archetype '${cv}' is not one of ${VERTICALS}`);
    if (!REGIONS.includes(cr)) prob.push(`${b}: FY28 Assigned Region '${cr}' is not one of ${REGIONS}`);
    if (!!chv !== !!chr) prob.push(`${b}: only one of Change: Vertical ('${chv}') and Change: Region ('${chr}') is filled`);
    let v = cv, rg = cr, changed = false;
    if (chv && chr) { if (!VERTICALS.includes(chv)) prob.push(`${b}: Change: Vertical '${chv}' is not one of ${VERTICALS}`); if (!REGIONS.includes(chr)) prob.push(`${b}: Change: Region '${chr}' is not one of ${REGIONS}`); v = chv; rg = chr; changed = true; }
    const m = post ? /^(.+)-([^-]+)$/.exec(post) : null;
    if (!m) prob.push(`${b}: 'Post Change: Vert&Geo' '${post}' is not in the form Vertical-Region`); else if (m[1] !== v || m[2] !== rg) prob.push(`${b}: 'Post Change: Vert&Geo' says ${post} but the vertical and region columns say ${v}-${rg}`);
    books[b] = { current_vertical: cv, current_region: cr, vertical: v, region: rg, changed, type: typ };
  }
  if (!Object.keys(books).length) prob.push(`no books containing '${token}' found`);
  return { books, prob };
}

// check_book_index.py main. Returns the same findings; `parsed` carries what the run uses if the Owner confirms the uploaded file.
export function checkBookIndex(text, SEG) {
  const tok = SEG.params.book_filter; const cur = SEG.book_index; const curNew = new Set(SEG.new_books || []);
  const res = { result: 'match', structure_problems: [], only_in_csv: [], only_in_settings: [], region_differences: {}, cell_differences: {}, new_book_differences: [], books_in_csv: 0, books_in_settings: Object.keys(cur).length, kind: 'regions', parsed: null, differences: 0 };
  if (SEG.book_cells) {
    res.kind = 'cells'; const { books: nb, prob } = parseCells(text, tok, SEG.params.fy28_segment, SEG.book_index_country); const cc = SEG.book_cells;
    res.books_in_csv = Object.keys(nb).length; res.books_in_settings = Object.keys(cc).length;
    if (prob.length) { res.structure_problems = prob; res.result = 'problem'; return res; }
    res.only_in_csv = sortedDiff(new Set(Object.keys(nb)), new Set(Object.keys(cc))); res.only_in_settings = sortedDiff(new Set(Object.keys(cc)), new Set(Object.keys(nb)));
    for (const b of Object.keys(cc)) if (b in nb && (cc[b].vertical !== nb[b].vertical || cc[b].region !== nb[b].region)) res.cell_differences[b] = [[cc[b].vertical, cc[b].region], [nb[b].vertical, nb[b].region]];
    res.parsed = { book_cells: Object.fromEntries(Object.entries(nb).map(([b, x]) => [b, { vertical: x.vertical, region: x.region }])), book_index: Object.fromEntries(Object.entries(nb).map(([b, x]) => [b, x.region])), new_books: null };
  } else {
    const rows = readRows(text); const hi = rows.slice(0, 30).findIndex((r) => r.some((c) => c.includes('Account Book Name')) && r.some((c) => c.includes('Assigned Region')));
    if (hi < 0) { res.structure_problems = ['cannot find the header row (Account Book Name, Assigned Region) in the file']; res.result = 'problem'; return res; }
    const h = rows[hi]; const ib = h.findIndex((c) => c.includes('Account Book Name')); const ir = h.findIndex((c) => c.includes('Assigned Region')); const itx = h.findIndex((c) => c.trim() === 'Type');
    const nw = {}; const newNew = new Set();
    for (const r of rows.slice(hi + 1)) if (r.length > Math.max(ib, ir) && r[ib].includes(tok)) { nw[r[ib].trim()] = r[ir].trim(); if (itx >= 0 && r.length > itx && r[itx].trim() === 'FY28 New') newNew.add(r[ib].trim()); }
    res.books_in_csv = Object.keys(nw).length;
    res.only_in_csv = sortedDiff(new Set(Object.keys(nw)), new Set(Object.keys(cur))); res.only_in_settings = sortedDiff(new Set(Object.keys(cur)), new Set(Object.keys(nw)));
    for (const b of Object.keys(cur)) if (b in nw && cur[b] !== nw[b]) res.region_differences[b] = [cur[b], nw[b]];
    if (itx >= 0) res.new_book_differences = [...new Set([...newNew].filter((x) => !curNew.has(x)).concat([...curNew].filter((x) => !newNew.has(x))))].sort();
    res.parsed = { book_index: nw, new_books: itx >= 0 ? [...newNew].sort() : null };
  }
  const diffs = res.only_in_csv.length + res.only_in_settings.length + Object.keys(res.region_differences).length + Object.keys(res.cell_differences).length + res.new_book_differences.length;
  const csvBooks = Object.keys(res.parsed.book_index); const bad = new Set([...res.only_in_csv, ...Object.keys(res.region_differences), ...Object.keys(res.cell_differences), ...res.new_book_differences]);
  res.books_match = csvBooks.filter((b) => !bad.has(b)).length;
  res.result = diffs ? 'differences' : 'match'; res.differences = diffs; return res;
}

// What the run uses when the Owner confirms the uploaded Book Index: the CSV's books and regions (cells for MM US) replace the bundled ones; everything else in the settings is unchanged.
export function withUploadedIndex(SEG, check) {
  const S = JSON.parse(JSON.stringify(SEG)); const p = check.parsed; S.book_index = p.book_index; if (p.book_cells) S.book_cells = p.book_cells;
  const keepNew = (SEG.new_books || []).filter((b) => b in S.book_index); S.new_books = p.new_books ? p.new_books : keepNew; return S;
}
