import fs from 'node:fs'; import path from 'node:path'; import crypto from 'node:crypto';
import { parseCsv } from './csvio.mjs'; import { loadDbx, runBuild } from './build.mjs'; import { finish } from './outputs.mjs';
const base = process.argv[2], seg = process.argv[3] || 'ent_ca', run = process.argv[4] || 'run1', dbxPath = process.argv[5];
const SEG = JSON.parse(fs.readFileSync(path.join(base, 'segments', seg + '.json'), 'utf8'));
const meta = JSON.parse(fs.readFileSync(path.join(base, 'runs', seg, run, 'run_meta.json'), 'utf8'));
const t0 = Date.now(); const text = fs.readFileSync(dbxPath, 'utf8'); const recs = []; parseCsv(text, (r) => recs.push(r)); console.log('parsed', recs.length, 'records', Date.now() - t0, 'ms');
const dbx = loadDbx(recs, SEG); recs.length = 0;
const today = meta.inputs ? '2026-11-17' : '';
const ctx = runBuild({ dbx, seg: SEG, segKey: seg, sets: meta.params._overrides, iteration: run, today });
const res = finish(ctx); console.log('built', Date.now() - t0, 'ms');
const outDir = path.join('/tmp/jsout', seg, run); fs.mkdirSync(outDir, { recursive: true });
for (const [k, v] of Object.entries(res.out)) fs.writeFileSync(path.join(outDir, k), v);
const sha = (p) => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
for (const k of Object.keys(res.out)) { const g = path.join(base, 'runs', seg, run, k); if (!fs.existsSync(g)) { console.log('NOGOLD', k); continue; } console.log(sha(g) === sha(path.join(outDir, k)) ? 'MATCH  ' : 'DIFF   ', k); }
