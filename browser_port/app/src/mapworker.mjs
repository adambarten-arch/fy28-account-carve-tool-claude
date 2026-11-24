import { runMap, segmentInfo, SEGMENT_KEYS, readTypes, RULES } from './mapcore.mjs';
async function* fileChunks(file) { const rd = file.stream().getReader(); for (;;) { const { done, value } = await rd.read(); if (done) break; yield value; } }
self.onmessage = async (e) => {
  const m = e.data;
  try {
    if (m.cmd === 'info') { self.postMessage({ type: 'info', segments: SEGMENT_KEYS.map(segmentInfo), rules: RULES }); return; }
    if (m.cmd === 'types') { const t = readTypes(m.text); self.postMessage({ type: 'types', types: t.types }); return; }
    if (m.cmd === 'run') { const r = await runMap({ ...m.opts, dbxSource: fileChunks(m.dbx), dbxName: m.dbx.name, dbxBytes: m.dbx.size, onProgress: (p) => self.postMessage({ type: 'progress', ...p }) }); self.postMessage({ type: 'result', ...r }); }
  } catch (err) { self.postMessage({ type: 'error', message: String((err && err.message) || err) }); }
};
