import fs from 'node:fs'; import { runMap } from './src/mapcore.mjs';
const [dbx, bi, kw = 'New,Overcarve'] = process.argv.slice(2);
async function* ch(p) { const s = fs.createReadStream(p); for await (const c of s) yield c; }
const t0 = Date.now();
const r = await runMap({ dbxSource: ch(dbx), dbxName: dbx, dbxBytes: fs.statSync(dbx).size, bookIndexText: fs.readFileSync(bi, 'utf8'), freeKeywords: kw.split(','), today: '2026-11-19' });
console.log('ms', Date.now() - t0, 'rss MB', Math.round(process.memoryUsage().rss / 1e6));
for (const k of r.order) { const x = r.results[k]; if (x.error) { console.log(k, 'ERROR', x.error); continue; }
  console.log(k, 'books', x.totalBooks, 'free', x.freeCount, 'avg', Math.round(x.segAvg), 'worst', x.worstBefore.cell, (x.worstBefore.gap * 100).toFixed(1) + '%', '->free', (x.worstAfterFree.gap * 100).toFixed(1) + '%', x.worstAfterFree.cell, '->all', (x.worstAfterAll.gap * 100).toFixed(1) + '%', 'moves', x.moves.map((m) => m.book.slice(-4) + ':' + m.kind[0]).join(' '), 'adj', x.adjacencyNote ? 'FALLBACK' : 'own', 'outside', x.outsideBefore, x.outsideAfterFree); }
console.log(r.types.slice(0, 8));
for (const k of ['mm_ca','ent_ca','mm_mx','cor_us']) { const x = r.results[k]; console.log(k, 'QC excluded', JSON.stringify(x.qcExcluded), 'avg', Math.round(x.segAvg)); }
for (const c of r.results.mm_ca.cells) console.log('CELL', c.label, 'books', c.booksBefore, 'supply', Math.round(c.supply), 'avg', Math.round(c.avgBefore), 'gap', (c.gapBefore*100).toFixed(1));
