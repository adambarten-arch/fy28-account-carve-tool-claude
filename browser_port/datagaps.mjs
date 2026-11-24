import { toNum } from './pyrt.mjs';
import { toCsv } from './csvio.mjs';
const T = (s) => s.trim();
export function dataGaps(df, m, P, bookIndex, hardCols) {
  const R = []; const GAP_ROWS = []; const GAP_CAP = 5000;
  const dfF = df.filter((r) => T(r['Account: ID']) !== ''); const mF = m.filter((x) => T(x.r['Account: ID']) !== '').map((x) => x.r);
  const par = new Map(); for (const r of dfF) par.set(r['Account: ID'], r['Account: Ult Parent ID']);
  const add = (check, scope, n, total, severity, ex, note, isSeries) => {
    if (isSeries && n) for (const a of ex.slice(0, GAP_CAP)) GAP_ROWS.push({ scope, check, account_id: a, ult_parent_id: par.has(a) ? par.get(a) : '' });
    R.push({ check, scope, rows: n, of_rows: total, severity: n ? severity : 'ok', examples: ex.slice(0, 5).map(String).join('; '), note });
  };
  const idc = 'Account: ID'; const ids = new Set(dfF.map((r) => r[idc]));
  for (const [scope, d] of [['file', dfF], ['segment', mF]]) {
    const N = d.length; const pick = (f) => d.filter(f).map((r) => r[idc]);
    const acv = d.map((r) => toNum(r.active_acv_usd));
    const sel = (f) => { const o = []; d.forEach((r, i) => { if (f(r, i)) o.push(r[idc]); }); return o; };
    let x;
    x = pick((r) => r['child/parent'] === ''); add('Blank child/parent role', scope, x.length, N, 'flag', x, 'Role blank; row still sums under its Ult Parent ID, but is not a Parent or Child for logic that uses the role.', true);
    x = pick((r) => !ids.has(r['Account: Ult Parent ID'])); add('Ult Parent ID has no account row', scope, x.length, N, 'flag', x, 'Ultimate parent account is not in the export; hierarchy has no Parent row and is dropped from hierarchy logic.', true);
    x = sel((r, i) => Number.isNaN(acv[i])); add('Blank or non-numeric ACV', scope, x.length, N, 'flag', x, 'Counted as 0 in the customer rollup.', true);
    x = sel((r, i) => acv[i] < 0); add('Negative ACV', scope, x.length, N, 'flag', x, 'Credits net against the hierarchy total; can change customer status.', true);
    const seen = new Set(); x = []; for (const r of d) { if (seen.has(r[idc])) x.push(r[idc]); else seen.add(r[idc]); } add('Duplicate account id', scope, x.length, N, 'error', x, 'Same account twice; double-counts ACV and BEAR.', true);
    x = pick((r) => r['Account: Ult Parent ID'] === ''); add('Blank Ult Parent ID', scope, x.length, N, 'error', x, 'Cannot roll up.', true);
    x = pick((r) => Number.isNaN(toNum(r['ASA New BEAR (Account Ext)']))); add('Blank BEAR (account)', scope, x.length, N, 'flag', x, 'Treated as 0 in balance.', true);
    x = pick((r) => Number.isNaN(toNum(r['ASA New BEAR: Hierarchy AGG (Account Ext)']))); add('Blank BEAR (hierarchy aggregate)', scope, x.length, N, 'flag', x, 'Treated as 0 in balance.', true);
    x = pick((r) => T(r.billing_country) === ''); add('Blank billing country', scope, x.length, N, 'flag', x, 'Fails the country test where one applies.', true);
    x = pick((r) => ['', 'null'].includes(T(r['Book: Name']))); add("Book is 'null' or blank", scope, x.length, N, 'info', x, 'Account has no book (normal for unassigned accounts).', true);
  }
  const n = mF.length; const unm = []; const sU = new Set();
  for (const r of mF) if (!(r['Book: Name'] in bookIndex) && !sU.has(r['Book: Name'])) { sU.add(r['Book: Name']); unm.push(r['Book: Name']); }
  const unmN = mF.filter((r) => !(r['Book: Name'] in bookIndex)).length;
  add('Book not in Book Index', 'segment', unmN, n, 'error', unm, 'Book matches the filter but has no region in the Book Index; hierarchy shows as Unmapped.', false);
  for (const c of hardCols) add(`Hard-lock column missing values (${c})`, 'segment', mF.filter((r) => T(r[c.trim()]) === '').length, n, 'info', [], 'Blank = no hard lock. Confirm the column was refreshed in this export.', false);
  const ps = new Map(); for (const r of mF) { let s = ps.get(r['Account: Ult Parent ID']); if (!s) { s = new Set(); ps.set(r['Account: Ult Parent ID'], s); } s.add(r['Book: Name']); }
  const split = [...ps.entries()].filter(([, s]) => s.size > 1).map(([k]) => k).sort();
  add('Hierarchy split across books', 'segment', split.length, ps.size, 'flag', split, 'Children booked differently from the parent (mixed hierarchies list).', false);
  return { gaps: toCsv([['check', 's'], ['scope', 's'], ['rows', 'i'], ['of_rows', 'i'], ['severity', 's'], ['examples', 's'], ['note', 's']], R),
           gapRows: toCsv([['scope', 's'], ['check', 's'], ['account_id', 's'], ['ult_parent_id', 's']], GAP_ROWS) };
}
