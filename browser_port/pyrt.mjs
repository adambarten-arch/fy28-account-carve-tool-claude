// Python/pandas/numpy numeric and formatting behaviours the engine relies on.
// Python >=3.12 builtin sum() of floats: Neumaier compensated summation.
export const SUM_MODE = { compensated: false }; // false = Python <=3.11 builtin sum (what the reference runs used); true = Python >=3.12
export function pySum(arr) {
  if (!SUM_MODE.compensated) { let s = 0; for (const x of arr) s += x; return s; }
  let allInt = true;
  for (const x of arr) { if (!Number.isInteger(x)) { allInt = false; break; } }
  if (allInt) { let s = 0; for (const x of arr) s += x; return s; }
  let f = 0, c = 0;
  for (const x of arr) {
    const t = f + x;
    if (Math.abs(f) >= Math.abs(x)) c += (f - t) + x; else c += (x - t) + f;
    f = t;
  }
  if (c && Number.isFinite(c)) f += c;
  return f;
}
// numpy float64 pairwise sum (Series.sum / ndarray.sum on a contiguous array)
export function npSum(a, lo = 0, n = a.length) {
  if (n < 8) { let r = 0; for (let i = 0; i < n; i++) r += a[lo + i]; return n === 0 ? 0 : r; }
  if (n <= 128) {
    const r = [a[lo], a[lo+1], a[lo+2], a[lo+3], a[lo+4], a[lo+5], a[lo+6], a[lo+7]];
    let i;
    for (i = 8; i < n - (n % 8); i += 8) for (let j = 0; j < 8; j++) r[j] += a[lo + i + j];
    let res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
    for (; i < n; i++) res += a[lo + i];
    return res;
  }
  let n2 = Math.floor(n / 2); n2 -= n2 % 8;
  return npSum(a, lo, n2) + npSum(a, lo + n2, n - n2);
}
// pandas groupby-sum accumulator (Kahan)
export class KSum { constructor(){ this.s = 0; this.c = 0; } add(v){ const y = v - this.c; const t = this.s + y; this.c = (t - this.s) - y; this.s = t; } get v(){ return this.s; } }
export function groupSum(keys, vals) { const m = new Map(); for (let i = 0; i < keys.length; i++) { let k = m.get(keys[i]); if (!k) { k = new KSum(); m.set(keys[i], k); } k.add(vals[i]); } const o = new Map(); for (const [k, v] of m) o.set(k, v.v); return o; }
export function roundHalfEven(x) { const f = Math.floor(x), d = x - f; if (d < 0.5) return f; if (d > 0.5) return f + 1; return f % 2 === 0 ? f : f + 1; }
export function pyRound(x, nd) {
  if (!Number.isFinite(x)) return x;
  const s = Math.abs(x).toFixed(Math.min(100, nd + 60)); const dot = s.indexOf('.');
  const head = s.slice(0, dot + 1 + nd), tail = s.slice(dot + 1 + nd);
  let out;
  if (/^50*$/.test(tail)) { // exact tie: half even
    const digits = head.replace('.', ''); const last = Number(digits[digits.length - 1]);
    out = Number(Math.abs(x).toFixed(nd)); const down = Number(head);
    out = (last % 2 === 0) ? down : Number((down + Math.pow(10, -nd)).toFixed(nd));
  } else out = Number(Math.abs(x).toFixed(nd));
  return x < 0 ? -out : out;
}
export function pyFloat(x) { // repr(float) as Python prints it; NaN -> '' handled by callers
  if (Number.isNaN(x)) return '';
  if (x === Infinity) return 'inf'; if (x === -Infinity) return '-inf';
  if (x === 0) return Object.is(x, -0) ? '-0.0' : '0.0';
  const e = x.toExponential(); const m = /^(-?)(\d)(?:\.(\d+))?e([+-]\d+)$/.exec(e);
  const sign = m[1], digs = m[2] + (m[3] || ''), exp = parseInt(m[4], 10);
  if (exp >= -4 && exp < 16) {
    if (exp >= 0) { const ip = digs.padEnd(exp + 1, '0').slice(0, exp + 1); const fp = digs.slice(exp + 1) || '0'; return sign + ip + '.' + fp; }
    return sign + '0.' + '0'.repeat(-exp - 1) + digs;
  }
  const mant = digs.length > 1 ? digs[0] + '.' + digs.slice(1) : digs;
  const ae = Math.abs(exp); return sign + mant + 'e' + (exp < 0 ? '-' : '+') + (ae < 10 ? '0' + ae : ae);
}
// numpy percentile, linear, as pandas calls it (q given as fraction; pandas multiplies by 100, numpy divides)
export function npQuantile(sortedVals, q) {
  const n = sortedVals.length; if (n === 0) return NaN;
  const qq = (q * 100) / 100; const vi = (n - 1) * qq; const lo = Math.floor(vi); const hi = Math.min(lo + 1, n - 1); const g = vi - lo;
  const a = sortedVals[lo], b = sortedVals[hi]; const diff = b - a;
  return g >= 0.5 ? b - diff * (1 - g) : a + diff * g;
}
export function toNum(s) { // pd.to_numeric(errors="coerce")
  if (typeof s === 'number') return s; if (s == null) return NaN; const t = s.trim(); if (t === '') return NaN;
  return /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(t) ? Number(t) : NaN;
}
export const nz = (x) => (Number.isNaN(x) ? 0 : x);
export function stableSortBy(arr, keyFn, desc = false) { // pandas sort_values semantics for ties: original order kept
  const idx = arr.map((v, i) => [keyFn(v), i, v]);
  idx.sort((p, q) => (p[0] < q[0] ? (desc ? 1 : -1) : p[0] > q[0] ? (desc ? -1 : 1) : p[1] - q[1]));
  return idx.map((p) => p[2]);
}
export function modeFirst(vals) { const c = new Map(); for (const v of vals) c.set(v, (c.get(v) || 0) + 1); let best = null, bc = -1; for (const k of [...c.keys()].sort()) { if (c.get(k) > bc) { best = k; bc = c.get(k); } } return best; }

// numpy npy_aquicksort for float64 (introsort: median-of-3 quicksort, insertion sort for <=16, heapsort past depth limit).
// This is the order pandas sort_values(kind="quicksort") produces for tied values on CPUs without a SIMD sort path.
export function npArgsort(v) {
  const num = v.length; const tosort = new Int32Array(num); for (let i = 0; i < num; i++) tosort[i] = i;
  if (num < 2) return Array.from(tosort);
  const msb = (n) => { let d = 0; while (n > 1) { n >>= 1; d++; } return d; };
  const less = (a, b) => a < b || (b !== b && a === a);
  const stack = []; const depthStack = []; let pl = 0, pr = num - 1; let cdepth = msb(num) * 2;
  const swap = (i, j) => { const t = tosort[i]; tosort[i] = tosort[j]; tosort[j] = t; };
  const heap = (lo, n) => { // aheapsort on tosort[lo .. lo+n-1], 1-based like numpy
    const a = (i) => lo + i - 1; let i, j, l, tmp;
    for (l = n >> 1; l > 0; --l) { tmp = tosort[a(l)]; for (i = l, j = l << 1; j <= n;) { if (j < n && less(v[tosort[a(j)]], v[tosort[a(j + 1)]])) j += 1; if (less(v[tmp], v[tosort[a(j)]])) { tosort[a(i)] = tosort[a(j)]; i = j; j += j; } else break; } tosort[a(i)] = tmp; }
    for (; n > 1;) { tmp = tosort[a(n)]; tosort[a(n)] = tosort[a(1)]; n -= 1; for (i = 1, j = 2; j <= n;) { if (j < n && less(v[tosort[a(j)]], v[tosort[a(j + 1)]])) j++; if (less(v[tmp], v[tosort[a(j)]])) { tosort[a(i)] = tosort[a(j)]; i = j; j += j; } else break; } tosort[a(i)] = tmp; }
  };
  for (;;) {
    let skipInsertion = false;
    if (cdepth < 0) { heap(pl, pr - pl + 1); skipInsertion = true; }
    else {
      while ((pr - pl) > 15) {
        if (cdepth < 0) { heap(pl, pr - pl + 1); skipInsertion = true; break; }
        const pm = pl + ((pr - pl) >> 1);
        if (less(v[tosort[pm]], v[tosort[pl]])) swap(pm, pl);
        if (less(v[tosort[pr]], v[tosort[pm]])) swap(pr, pm);
        if (less(v[tosort[pm]], v[tosort[pl]])) swap(pm, pl);
        const vp = v[tosort[pm]]; let pi = pl, pj = pr - 1; swap(pm, pj);
        for (;;) { do { ++pi; } while (less(v[tosort[pi]], vp)); do { --pj; } while (less(vp, v[tosort[pj]])); if (pi >= pj) break; swap(pi, pj); }
        const pk = pr - 1; swap(pi, pk);
        if (pi - pl < pr - pi) { stack.push(pi + 1, pr); pr = pi - 1; } else { stack.push(pl, pi - 1); pl = pi + 1; }
        depthStack.push(--cdepth);
      }
    }
    if (!skipInsertion) {
      for (let pi = pl + 1; pi <= pr; ++pi) { const vi = tosort[pi]; const vp = v[vi]; let pj = pi; let pk = pi - 1; while (pj > pl && less(vp, v[tosort[pk]])) { tosort[pj--] = tosort[pk--]; } tosort[pj] = vi; }
    }
    if (!stack.length) break;
    pr = stack.pop(); pl = stack.pop(); cdepth = depthStack.pop();
  }
  return Array.from(tosort);
}
// pandas DataFrame.sort_values(col) on a float column (single key, kind="quicksort"): NaNs last, descending reverses before and after.
export function pdSortValues(arr, keyFn, desc = false) {
  const keys = arr.map(keyFn); const idx = []; const nanIdx = []; keys.forEach((k, i) => (Number.isNaN(k) ? nanIdx.push(i) : idx.push(i)));
  let nn = idx.map((i) => keys[i]); let ni = idx;
  if (desc) { nn = nn.slice().reverse(); ni = ni.slice().reverse(); }
  const ord = npArgsort(Float64Array.from(nn)); let res = ord.map((o) => ni[o]);
  if (desc) res = res.reverse();
  return res.concat(nanIdx).map((i) => arr[i]);
}
