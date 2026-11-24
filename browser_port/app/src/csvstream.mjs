// Streaming CSV parser. Same rules as csvio.parseCsv (RFC4180 quotes, embedded newlines, CRLF, blank lines skipped),
// but fed in chunks and able to skip unwanted columns without building their strings (setKeep).
export class CsvStream {
  constructor(onRow) { this.onRow = onRow; this.row = []; this.field = ''; this.flen = 0; this.fi = 0; this.inQ = false; this.started = false; this.pendQ = false; this.pendCR = false; this.keep = null; this.skip = false; }
  setKeep(flags) { this.keep = flags; this.skip = this.keep !== null && !this.keep[this.fi]; }
  _endField() { this.row.push(this.skip ? '' : this.field); this.field = ''; this.flen = 0; this.fi++; this.skip = this.keep !== null && !this.keep[this.fi]; }
  _endRow() {
    if (this.started || this.flen > 0 || this.row.length) { this.row.push(this.skip ? '' : this.field); const r = this.row; this.row = []; this.field = ''; this.flen = 0; this.fi = 0; this.started = false; this.skip = this.keep !== null && !this.keep[0]; this.onRow(r); }
    else { this.row = []; this.field = ''; this.flen = 0; this.fi = 0; this.started = false; }
  }
  push(text) {
    const n = text.length; let i = 0;
    while (i < n) {
      if (this.pendCR) { this.pendCR = false; if (text.charCodeAt(i) === 10) { i++; continue; } }
      if (this.pendQ) { this.pendQ = false; if (text.charCodeAt(i) === 34) { if (!this.skip) this.field += '"'; this.flen++; i++; continue; } this.inQ = false; }
      if (this.inQ) {
        const j = text.indexOf('"', i);
        if (j < 0) { if (!this.skip) this.field += text.slice(i); this.flen += n - i; i = n; break; }
        if (j > i) { if (!this.skip) this.field += text.slice(i, j); this.flen += j - i; }
        i = j + 1;
        if (i >= n) { this.pendQ = true; break; }
        if (text.charCodeAt(i) === 34) { if (!this.skip) this.field += '"'; this.flen++; i++; } else this.inQ = false;
        continue;
      }
      const c = text.charCodeAt(i);
      if (c === 34 && this.flen === 0) { this.inQ = true; this.started = true; i++; continue; }
      if (c === 44) { this._endField(); this.started = true; i++; continue; }
      if (c === 10 || c === 13) { i++; if (c === 13) { if (i < n) { if (text.charCodeAt(i) === 10) i++; } else this.pendCR = true; } this._endRow(); continue; }
      let j = i + 1; while (j < n) { const d = text.charCodeAt(j); if (d === 44 || d === 10 || d === 13) break; j++; }
      if (!this.skip) this.field += text.slice(i, j); this.flen += j - i; this.started = true; i = j;
    }
  }
  end() { if (this.pendQ) { this.pendQ = false; this.inQ = false; } if (this.started || this.flen > 0 || this.row.length) { this.row.push(this.skip ? '' : this.field); const r = this.row; this.row = []; this.field = ''; this.flen = 0; this.started = false; this.onRow(r); } }
}
