import fs from 'node:fs'; import path from 'node:path'; import crypto from 'node:crypto';
const [base, outFile, version] = process.argv.slice(2); const keys = ['cor_us', 'ent_ca', 'ent_mx', 'mm_ca', 'mm_mx', 'mm_us', 'sel_us'];
const segs = {}, stamp = {};
for (const k of keys) { const t = fs.readFileSync(path.join(base, 'segments', k + '.json'), 'utf8'); segs[k] = JSON.parse(t); stamp[k] = { version, hash: crypto.createHash('sha256').update(t).digest('hex').slice(0, 10), file: k + '.json' }; }
fs.writeFileSync(outFile, `export const SEGMENTS = ${JSON.stringify(segs)};\nexport const SETTINGS_STAMP = ${JSON.stringify(stamp)};\n`);
console.log('settings', keys.length, fs.statSync(outFile).size, 'bytes');
