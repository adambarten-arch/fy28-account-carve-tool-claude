import fs from 'node:fs'; import path from 'node:path'; import crypto from 'node:crypto';
import { SUM_MODE } from '../pyrt.mjs'; if (process.env.SUM === 'comp') SUM_MODE.compensated = true;
import { runCarve } from './src/core.mjs';
const [seg, dbxPath, biPath, refDir, today, allow, ...tol] = process.argv.slice(2);
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
const t0 = Date.now(); let peak = 0; const tick = setInterval(() => { peak = Math.max(peak, process.memoryUsage().rss); }, 50);
async function* src() { const s = fs.createReadStream(dbxPath, { highWaterMark: 1 << 20 }); for await (const c of s) yield c; }
const tolerances = Object.fromEntries(tol.map((x) => x.split('=')));
const r = await runCarve({ segKey: seg, bookIndexText: fs.readFileSync(biPath, 'utf8'), bookIndexName: path.basename(biPath), dbxSource: src(), dbxName: path.basename(dbxPath), dbxBytes: fs.statSync(dbxPath).size, tolerances, iteration: 't1', today, allowDifferentBookIndex: allow === 'allow', onProgress: () => {} });
clearInterval(tick); peak = Math.max(peak, process.memoryUsage().rss);
console.log(seg, r.status, 'ms', Date.now() - t0, 'peakRSS MB', Math.round(peak / 1e6));
if (r.status !== 'done') { console.log(JSON.stringify({ ...r.check, parsed: undefined }).slice(0, 400)); process.exit(0); }
let bad = 0; if (refDir !== '-') for (const [k, v] of Object.entries(r.out)) { const g = path.join(refDir, k); if (!fs.existsSync(g)) continue; if (sha(fs.readFileSync(g)) !== sha(v)) { bad++; console.log('  DIFF', k); } }
console.log(bad ? bad + ' DIFFS' : 'ALL MATCH (' + Object.keys(r.out).length + ' files)', 'lock file', r.lockName, r.out[r.lockName].length);
