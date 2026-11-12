"""Nov 11: rows for the Carve-Fullcast Split hierarchies list (Locking Design Review). Usage: make_fc_split_rows.py <run_dir> <run_key> <out.json> [existing.json]
Reads <run_dir>/split_accounts.csv (written by build_carve.py when account_tests is on) and writes the rows for the dashboard dataset fc_split_rows;
if existing.json is given, its rows for other runs are kept and this run's rows are replaced."""
import sys, json, pandas as pd
run, rk, out = sys.argv[1:4]
keep = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else []
keep = [x for x in keep if x.get('run_key') != rk]
s = pd.read_csv(f'{run}/split_accounts.csv', dtype=str, keep_default_na=False)
seg, it = rk.split('/')
rows = [dict(r, account_bear=float(r['account_bear'] or 0), run_key=rk, segment=seg, iteration=it, rk_id=f'{rk}|{i:05d}') for i, r in enumerate(s.to_dict('records'))]
json.dump(keep + rows, open(out, 'w'), separators=(',', ':')); print(len(rows), 'rows for', rk, '| total', len(keep + rows))
