#!/usr/bin/env python3
"""Compare a replay folder with expected/. Usage (from inside the golden folder): python3 compare_replay.py <scratch_out>
Rules (SOP 1.8.5): six CSVs byte for byte; fullcast_lock_upload.csv with column iteration_date dropped;
run_meta.json with the inputs key dropped. stage.json is not compared."""
import csv, json, sys, filecmp, os
s = sys.argv[1]; ok = True
for f in ['book_summary','hierarchy_trace','account_makeup','lock_review','mixed_hierarchies_flagged','data_gaps']:
    r = filecmp.cmp('expected/%s.csv' % f, os.path.join(s, f + '.csv'), shallow=False); ok &= r; print(f, 'PASS' if r else 'FAIL')
def rows(p):
    with open(p, newline='') as fh:
        rd = list(csv.reader(fh)); i = rd[0].index('iteration_date')
        return [r[:i] + r[i+1:] for r in rd]
r = rows('expected/fullcast_lock_upload.csv') == rows(os.path.join(s, 'fullcast_lock_upload.csv')); ok &= r; print('fullcast_lock_upload (no iteration_date)', 'PASS' if r else 'FAIL')
a = json.load(open('expected/run_meta.json')); b = json.load(open(os.path.join(s, 'run_meta.json'))); a.pop('inputs', None); b.pop('inputs', None)
r = a == b; ok &= r; print('run_meta (no inputs)', 'PASS' if r else 'FAIL')
print('REPLAY PASS' if ok else 'REPLAY FAIL'); sys.exit(0 if ok else 1)
