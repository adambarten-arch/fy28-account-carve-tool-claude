"""Carve-Vibe proposal -> columns A-X of the 'FC: US_PVT_MM' tab (Fullcast export layout).
Usage: make_vibe_proposal_export.py <run_dir> <dbx.csv> <out_dir> <tag>
Writes <out_dir>/vibe_proposal_fc_AX_<tag>.csv   (real FC headers, for people)
       <out_dir>/vibe_export_<tag>.csv           (headers A..X, for the dashboard)
Rules (Adam, Nov 9): B Account Name, G Billing City, P Primary Industry, R-U change flags are blank (header kept).
currentNode = the proposed book. D and V both carry the hard/soft lock reason when the account has one."""
import sys, pandas as pd
run, dbx, out, tag = sys.argv[1:5]
# Use the DBX the run was built from (run_meta.json inputs.dbx_file). Pass "auto" as <dbx.csv> to resolve it; a different file is warned about.
import os, json, glob
_mp = f'{run}/run_meta.json'
_rec = (json.load(open(_mp)).get('inputs', {}) .get('dbx_file') if os.path.exists(_mp) else None)
if _rec:
    _found = [p for p in glob.glob(os.path.join(os.path.dirname(os.path.abspath(dbx)) if dbx != 'auto' else '.', '*')) if os.path.basename(p) == _rec]
    for _d in ['../../DBX csv', '../DBX csv', 'DBX csv', '.']:
        _p = os.path.join(_d, _rec)
        if os.path.exists(_p): _found = [_p]; break
    if dbx == 'auto':
        if not _found: sys.exit(f'run_meta names DBX {_rec} but it was not found; pass the path explicitly')
        dbx = _found[0]
    elif os.path.basename(dbx) != _rec:
        print(f'WARNING: run was built from {_rec} but you passed {os.path.basename(dbx)}; account sets will not match. Use "auto".')
elif dbx == 'auto': sys.exit('run_meta.json has no inputs.dbx_file; pass the DBX path explicitly')
print('DBX used:', os.path.basename(dbx))
a = pd.read_csv(f'{run}/account_makeup.csv', dtype=str, keep_default_na=False)
e = pd.read_csv(f'{run}/engine_account_placement.csv', dtype=str, keep_default_na=False)[['account_id', 'proposed_book', 'outcome']]
d = pd.read_csv(dbx, header=1, dtype=str, keep_default_na=False)
d.columns = [c.strip() for c in d.columns]
d = d.rename(columns={'Account: ID': 'account_id'}).drop_duplicates('account_id')
keep = ['account_id', 'Book: Vert&Geo', 'Account: Vert&Geo', 'AI Model Industry Archetype', 'FY27 Global Geography Segment']
miss = [c for c in keep if c not in d.columns]
if miss: sys.exit(f'DBX file lacks columns: {miss}')
import acct_export_common as _ax
ACCT = _ax.uses_account_tests(run)
if ACCT:
    _dfull = pd.read_csv(dbx, header=1, dtype=str, keep_default_na=False); _dfull.columns = [c.strip() for c in _dfull.columns]
    m = _ax.build(run, a, _dfull).merge(d[keep], on='account_id', how='left', suffixes=('', '_d'))
    print('Account tests run: counting only accounts that pass; incoming accounts are in the engine account file')
else:
    m = a.merge(e, on='account_id', how='left').merge(d[keep], on='account_id', how='left', suffixes=('', '_d'))
H = ['Identification Number', 'Account Name', 'ASA_Customer_Status', 'Book_Soft_Lock', 'Carving_Account_Book_Segment', 'currentNode', 'Billing City', 'Books_Name', 'ASA_BEAR', 'Billing State', 'FY28 Bear Hierarchy Agg', 'ASA_Customer_Status_Hierarchy', 'ASA_Vert_Geo_Book', 'ASA_Vert_Geo_Account\n Align sub-vert to Parent', 'AI_Model_Industry_Archetype\nAlign sub-vert to Parent', 'AI_Model Primary Industry', 'Account Geo', 'proposedChange', 'proposed_add', 'proposed_delete', 'modified', 'namedType', 'Fullcast Ultimate Parent Id', 'Parent Id']
L = [chr(65 + i) for i in range(24)]
def clean(s): return str(s).replace(',', ' ').replace('"', '').replace('\n', ' ').replace('\r', ' ').strip()
rows = []
for r in m.to_dict('records'):
    fy27 = r['fy27_book']; prop = r.get('proposed_book') or ''; oc = r.get('outcome') or ''
    node = prop if prop else (fy27 if oc.startswith('Left out') else 'Unassigned')
    cust = 1 if r['customer'] == 'Customer' else 0
    lock = r['family_lock_reason'] or r['account_lock_reason']
    role = r['role']
    rows.append([r['account_id'], '', cust, lock, r['fy28_segment'], node, '', fy27, r['account_bear'], r['billing_state'], r['hierarchy_bear'],
                 ('Ultimate Parent ' if role == 'Parent' else 'Child ') + ('Customer' if cust else 'Prospect'),
                 r['Book: Vert&Geo'], r['Account: Vert&Geo'], r['AI Model Industry Archetype'], '', r['FY27 Global Geography Segment'],
                 '', '', '', '', lock, r['hierarchy_id'], '' if role == 'Parent' else r['hierarchy_id']])
# Incoming families (pulled in from outside the segment's books) are in engine_placement.csv but not in the account lists.
# Add their accounts from the DBX; hierarchy BEAR (engine basis) goes on the parent row only, children carry 0.
ep = pd.read_csv(f'{run}/engine_placement.csv', dtype=str, keep_default_na=False)
inc = ep[ep['outcome'].str.startswith('Incoming')].set_index('hierarchy_id') if not ACCT else ep.iloc[0:0].set_index('hierarchy_id')
have = set(a['account_id'])
dd = pd.read_csv(dbx, header=1, dtype=str, keep_default_na=False); dd.columns = [c.strip() for c in dd.columns]
dd = dd.drop_duplicates('Account: ID')
dd = dd[dd['Account: Ult Parent ID'].isin(inc.index) & ~dd['Account: ID'].isin(have)]
BC, SC = 'ASA New BEAR\n(Account Ext)', 'ASA New BEAR: Hierarchy AGG\n(Account Ext)'
for r in dd.to_dict('records'):
    hid = r['Account: Ult Parent ID']; isp = r['child/parent'] == 'Parent' or r['Account: ID'] == hid
    cust = 1 if inc.loc[hid, 'customer'] == '1' else 0
    lock = r.get('Agg: Soft Lock Reason', '') or ''
    rows.append([r['Account: ID'], '', cust, lock, r.get('Carving Account Book Segment\n(Account Id)', ''), inc.loc[hid, 'proposed_book'], '', r['Book: Name'],
                 r[BC], r['billing_state'], inc.loc[hid, 'hierarchy_bear'] if isp else '0',
                 ('Ultimate Parent ' if isp else 'Child ') + ('Customer' if cust else 'Prospect'),
                 r['Book: Vert&Geo'], r['Account: Vert&Geo'], r['AI Model Industry Archetype'], '', r['FY27 Global Geography Segment'],
                 '', '', '', '', lock, hid, '' if isp else hid])
o = pd.DataFrame(rows, columns=H)
o.to_csv(f'{out}/vibe_proposal_fc_AX_{tag}.csv', index=False)
p = o.copy(); p.columns = L
for c in L: p[c] = p[c].map(clean)
p.to_csv(f'{out}/vibe_export_{tag}.csv', index=False)
moved = int((o['currentNode'] != o['Books_Name']).sum())
print(tag, len(o), 'rows | currentNode != Books_Name:', moved, '| Unassigned:', int((o.currentNode == 'Unassigned').sum()), '| with lock reason:', int((o['Book_Soft_Lock'] != '').sum()))

# Reconciliation check: per-book sum of column K must equal the engine's book BEAR (engine_book_summary.proposed_bear)
# plus BEAR of "Left out" families the engine leaves in their FY27 book (they stay in the book but the engine does not count them).
try:
    bs = pd.read_csv(f'{run}/engine_book_summary.csv', dtype=str).set_index('book')['proposed_bear'].astype(float)
    ek = o.assign(K=pd.to_numeric(o['FY28 Bear Hierarchy Agg'], errors='coerce').fillna(0)).groupby('currentNode')['K'].sum()
    # runs built before Nov 11: the engine left left-out families out of book totals (proposed_book blank), so add them back here; later runs count them already
    lo = ep[ep['outcome'].str.startswith('Left out') & (ep['proposed_book'] == '')].copy(); lo['hb'] = pd.to_numeric(lo['hierarchy_bear'], errors='coerce').fillna(0)
    lo = lo.groupby('current_book')['hb'].sum()
    exp = bs.add(lo.reindex(bs.index).fillna(0))
    diff = (ek.reindex(bs.index).fillna(0) - exp)
    bad = diff[diff.abs() > 1].sort_values()
    print('RECONCILE per-book K vs engine:', len(bs) - len(bad), 'of', len(bs), 'books match; total export', round(ek.reindex(bs.index).sum()), 'engine', round(exp.sum()))
    for b, v in bad.items(): print('  MISMATCH', b, round(v, 2))
    if len(bad): print('  -> check that the DBX file is the same vintage the run was built from (missing incoming families)')
except Exception as ex:
    print('RECONCILE skipped:', ex)
