import { pyFloat } from './pyrt.mjs';
// RFC4180-ish parser (quoted fields, embedded newlines, CRLF). Returns arrays of fields; skips fully blank lines like pandas.
export function parseCsv(text, onRow) {
  let i = 0; const n = text.length; let row = []; let field = ''; let inQ = false; let started = false;
  while (i < n) {
    const ch = text[i];
    if (inQ) {
      if (ch === '"') { if (text[i + 1] === '"') { field += '"'; i += 2; continue; } inQ = false; i++; continue; }
      field += ch; i++; continue;
    }
    if (ch === '"' && field === '') { inQ = true; started = true; i++; continue; }
    if (ch === ',') { row.push(field); field = ''; started = true; i++; continue; }
    if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && text[i + 1] === '\n') i++; i++;
      if (started || field !== '' || row.length) { row.push(field); onRow(row); }
      row = []; field = ''; started = false; continue;
    }
    field += ch; started = true; i++;
  }
  if (started || field !== '' || row.length) { row.push(field); onRow(row); }
}
// kinds: 's' string, 'i' int, 'f' float, 'b' bool, 'o' object (numbers print as float)
export function toCsv(cols, rows) {
  const esc = (s) => (/[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s);
  const out = [cols.map((c) => esc(c[0])).join(',')];
  for (const r of rows) {
    out.push(cols.map(([name, kind]) => {
      const v = r[name];
      if (v === null || v === undefined) return '';
      switch (kind) {
        case 'i': return Number.isNaN(v) ? '' : String(v);
        case 'f': return Number.isNaN(v) ? '' : pyFloat(v);
        case 'b': return v ? 'True' : 'False';
        case 'o': return typeof v === 'number' ? (Number.isNaN(v) ? '' : pyFloat(v)) : typeof v === 'boolean' ? (v ? 'True' : 'False') : esc(String(v));
        default: return esc(String(v));
      }
    }).join(','));
  }
  return out.join('\n') + '\n';
}
