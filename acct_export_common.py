"""Nov 11: shared helper for the Carve-Vibe exports of runs built with account tests (params.account_tests = true).
Only accounts that pass the FY28 segment and billing country tests are counted. Returns the same frame the old exports built from
account_makeup.csv, but limited to the accounts in engine_account_placement.csv (passing accounts, split units, incoming accounts),
with the unit's BEAR on one row per unit (the parent, else the largest-BEAR account) and 0 on the rest."""
import json, os, pandas as pd
def uses_account_tests(run):
    try: return bool(json.load(open(f'{run}/run_meta.json')).get('params', {}).get('account_tests'))
    except Exception: return False
def build(run, a, d_full):
    e = pd.read_csv(f'{run}/engine_account_placement.csv', dtype=str, keep_default_na=False)
    ep = pd.read_csv(f'{run}/engine_placement.csv', dtype=str, keep_default_na=False).drop_duplicates('hierarchy_id').set_index('hierarchy_id')
    e = e.drop_duplicates('account_id')
    m = e[['account_id', 'hierarchy_id', 'proposed_book', 'outcome', 'source']].rename(columns={'hierarchy_id': 'unit_id'})
    a = a.drop_duplicates('account_id')
    m = m.merge(a, on='account_id', how='left')
    dd = d_full.drop_duplicates('Account: ID').set_index('Account: ID')
    BC = 'ASA New BEAR\n(Account Ext)'
    new = m['hierarchy_id'].isna() | m['hierarchy_id'].eq('')
    for i in m.index[new]:
        aid = m.at[i, 'account_id']
        if aid not in dd.index: continue
        r = dd.loc[aid]; uid = m.at[i, 'unit_id']; real = str(r['Account: Ult Parent ID'])
        isp = r['child/parent'] == 'Parent' or aid == real
        for k, v in {'hierarchy_id': real, 'role': 'Parent' if isp else 'Child', 'fy27_book': r['Book: Name'], 'billing_state': r['billing_state'],
                     'account_bear': r[BC], 'fy28_segment': r.get('Carving Account Book Segment\n(Account Id)', ''), 'family_lock_reason': r.get('Agg: Soft Lock Reason', '') or '',
                     'account_lock_reason': '', 'hierarchy_outcome': '', 'billing_country': r.get('Account: Billing Country', '')}.items(): m.at[i, k] = v
    m['hierarchy_id'] = m['hierarchy_id'].fillna('')
    # customer flag and unit BEAR from the engine's own placement (filtered basis)
    m['customer'] = [('Customer' if (ep.at[u, 'customer'] in ('1', '1.0') if u in ep.index else False) else 'Prospect') for u in m['unit_id']]
    m['account_bear'] = pd.to_numeric(m['account_bear'], errors='coerce').fillna(0)
    m['_head'] = False
    for u, g in m.groupby('unit_id'):
        par = g[g['role'] == 'Parent']
        i = par.index[0] if len(par) else g['account_bear'].idxmax()
        m.at[i, '_head'] = True
    m['hierarchy_bear'] = [float(ep.at[u, 'hierarchy_bear']) if (h and u in ep.index) else 0.0 for u, h in zip(m['unit_id'], m['_head'])]
    for c in ('family_lock_reason', 'account_lock_reason', 'hierarchy_outcome', 'fy28_segment', 'billing_state'):
        if c not in m: m[c] = ''
        m[c] = m[c].fillna('')
    return m
