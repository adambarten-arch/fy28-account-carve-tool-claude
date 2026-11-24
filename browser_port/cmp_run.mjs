import { SUM_MODE } from './pyrt.mjs'; if (process.env.SUM === 'comp') SUM_MODE.compensated = true;
import fs from 'node:fs'; import path from 'node:path'; import crypto from 'node:crypto';
import { parseCsv } from './csvio.mjs'; import { loadDbx, runBuild } from './build.mjs'; import { finish } from './outputs.mjs';
const [base, seg, run, dbxPath, refDir, today, ...sets] = process.argv.slice(2);
const SEG = JSON.parse(fs.readFileSync(path.join(base, 'segments', seg + '.json'), 'utf8'));
const t0 = Date.now(); const recs = []; parseCsv(fs.readFileSync(dbxPath, 'utf8'), (r) => recs.push(r)); const dbx = loadDbx(recs, SEG); recs.length = 0;
const ctx = runBuild({ dbx, seg: SEG, segKey: seg, sets, iteration: run, today }); const res = finish(ctx);
console.log(seg, 'built in', Date.now() - t0, 'ms; heap MB', Math.round(process.memoryUsage().rss / 1e6));
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex'); let bad = 0;
for (const [k, v] of Object.entries(res.out)) { const g = path.join(refDir, k); if (!fs.existsSync(g)) { console.log('  noref', k); continue; } const same = sha(fs.readFileSync(g)) === sha(v); if (!same) { bad++; fs.mkdirSync('/tmp/jsout/' + seg, { recursive: true }); fs.writeFileSync('/tmp/jsout/' + seg + '/' + k, v); } console.log('  ' + (same ? 'MATCH' : 'DIFF ') + ' ' + k); }
console.log(bad ? `${bad} DIFFS` : 'ALL MATCH');
