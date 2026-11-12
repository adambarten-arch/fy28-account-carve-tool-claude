"""Carve-Vibe proposal -> FC: US_PVT_MM tab layout (33 cols). Usage: make_vibe_fc_format.py <run_dir> <segment.json> <dbx.csv> <owner_ids.json> <out.csv>"""
import sys, json, pandas as pd
run, seg, dbx, own, out = sys.argv[1:6]
S = json.load(open(seg)); cells = S['book_cells']; owners = json.load(open(own))
a = pd.read_csv(f'{run}/account_makeup.csv', dtype=str, keep_default_na=False)
e = pd.read_csv(f'{run}/engine_account_placement.csv', dtype=str, keep_default_na=False)[['account_id','proposed_book','outcome']]
d = pd.read_csv(dbx, header=1, dtype=str, keep_default_na=False)
d.columns = [c.strip() for c in d.columns]
d = d.rename(columns={'Account: ID':'account_id'}).drop_duplicates('account_id')
import acct_export_common as _ax
if _ax.uses_account_tests(run):
    _dfull = pd.read_csv(dbx, header=1, dtype=str, keep_default_na=False); _dfull.columns = [c.strip() for c in _dfull.columns]
    m = _ax.build(run, a, _dfull).merge(d, on='account_id', how='left', suffixes=('','_d'))
    for _c in ('AI Model Industry Archetype','FY27 Global Geography Segment','Book: Vert&Geo','Account: Vert&Geo','FP Owner'):
        if _c not in m: m[_c] = ''
    m['hierarchy_outcome'] = m.get('hierarchy_outcome', '')
else:
    m = a.merge(e, on='account_id', how='left').merge(d, on='account_id', how='left', suffixes=('','_d'))
H = ['Identification Number','Account Name','ASA_Customer_Status','Book_Soft_Lock','Carving_Account_Book_Segment','currentNode','Account_Owner_First_Purchase_Owner','Books_Name','ASA_BEAR','Billing State','FY28 Bear Hierarchy Agg','ASA_Customer_Status_Hierarchy','ASA_Vert_Geo_Book','ASA_Vert_Geo_Account\n Align sub-vert to Parent','AI_Model_Industry_Archetype\nAlign sub-vert to Parent','AI_Model Primary Industry','Account Geo','proposedChange','proposed_add','proposed_delete','modified','namedType','Fullcast Ultimate Parent Id','Parent Id','Derived Metrics >>','Disruption?','current node book vert','current node book geo','current node book vert/geo','Vert Aligned ','Geo Aligned ','Geo/vert aligned','Book Owner ID']
ts = pd.Timestamp.now(tz='UTC').strftime('%Y-%m-%dT%H:%M:%S.000Z')
rows = []
for r in m.to_dict('records'):
    fy27 = r['fy27_book']; prop = r['proposed_book']; oc = r['outcome']
    if prop: node = prop
    elif oc.startswith('Left out'): node = fy27
    else: node = 'Unassigned'
    moved = node != fy27
    cust = 1 if r['customer'] == 'Customer' else 0
    ho = r['hierarchy_outcome']
    named = 'Named Account' if ho == 'Hard lock' else ('Named Account (Soft Lock)' if ho == 'Soft lock' else '')
    c = cells.get(node)
    if c:
        bv, bg = c['vertical'], c['region']; arch = r['AI Model Industry Archetype']; geo = r['FY27 Global Geography Segment']
        va = int(arch == bv); ga = int(geo == bg)
        cv = [bv, bg, f'{bv}-{bg}', va, ga, int(va and ga), owners.get(node, '')]
    else: cv = ['#N/A']*7
    role = r['role']
    rows.append([r['account_id'], '', cust, r['Account Book: Soft Lock\n(Account Ext)'] if 'Account Book: Soft Lock\n(Account Ext)' in r else '',
        r['Carving Account Book Segment\n(Account Id)'] if 'Carving Account Book Segment\n(Account Id)' in r else r['fy28_segment'],
        node, 1 if r['FP Owner'] == 'TRUE' else 0, fy27, r['account_bear'], r['billing_state'], r['hierarchy_bear'],
        ('Ultimate Parent ' if role == 'Parent' else 'Child ') + ('Customer' if cust else 'Prospect'),
        r['Book: Vert&Geo'], r['Account: Vert&Geo'], r['AI Model Industry Archetype'], '', r['FY27 Global Geography Segment'],
        'added' if moved else '', 1 if moved else 0, 0, ts if moved else '', named,
        r['Account: Ult Parent ID'], '' if role == 'Parent' else r['Account: Ult Parent ID'], '-', int(moved)] + cv)
o = pd.DataFrame(rows, columns=H); o.to_csv(out, index=False)
print(len(o), 'rows; moved', int(o['Disruption?'].sum()), '; unassigned', int((o.currentNode == 'Unassigned').sum()))
