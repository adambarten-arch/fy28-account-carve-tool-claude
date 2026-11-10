"""Carve-Vibe proposal -> columns A-X of the 'FC: US_PVT_MM' tab (Fullcast export layout).
Usage: make_vibe_proposal_export.py <run_dir> <dbx.csv> <out_dir> <tag>
Writes <out_dir>/vibe_proposal_fc_AX_<tag>.csv   (real FC headers, for people)
       <out_dir>/vibe_export_<tag>.csv           (headers A..X, for the dashboard)
Rules (Adam, Nov 9): B Account Name, G Billing City, P Primary Industry, R-U change flags are blank (header kept).
currentNode = the proposed book. D and V both carry the hard/soft lock reason when the account has one."""
import sys, pandas as pd
run, dbx, out, tag = sys.argv[1:5]
a = pd.read_csv(f'{run}/account_makeup.csv', dtype=str, keep_default_na=False)
e = pd.read_csv(f'{run}/engine_account_placement.csv', dtype=str, keep_default_na=False)[['account_id', 'proposed_book', 'outcome']]
d = pd.read_csv(dbx, header=1, dtype=str, keep_default_na=False)
d.columns = [c.strip() for c in d.columns]
d = d.rename(columns={'Account: ID': 'account_id'}).drop_duplicates('account_id')
keep = ['account_id', 'Book: Vert&Geo', 'Account: Vert&Geo', 'AI Model Industry Archetype', 'FY27 Global Geography Segment']
miss = [c for c in keep if c not in d.columns]
if miss: sys.exit(f'DBX file lacks columns: {miss}')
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
o = pd.DataFrame(rows, columns=H)
o.to_csv(f'{out}/vibe_proposal_fc_AX_{tag}.csv', index=False)
p = o.copy(); p.columns = L
for c in L: p[c] = p[c].map(clean)
p.to_csv(f'{out}/vibe_export_{tag}.csv', index=False)
moved = int((o['currentNode'] != o['Books_Name']).sum())
print(tag, len(o), 'rows | currentNode != Books_Name:', moved, '| Unassigned:', int((o.currentNode == 'Unassigned').sum()), '| with lock reason:', int((o['Book_Soft_Lock'] != '').sum()))
