"""Build the Carve-Vibe vs Carve-Fullcast comparison rows for one run (dashboard dataset compare_rows).
  python3 make_compare_rows.py <run_dir> <run_key> <book_prefix> <fc_rows.json> [--out compare_rows_<tag>.json]
run_dir: runs/<segment>/<iteration> (needs engine_book_summary.csv, engine_account_placement.csv, <segment>_<iteration>_fullcast_lock_upload.csv, fullcast_audit.json).
run_key: segment/iteration (e.g. sel_us/run6). book_prefix: e.g. SEL_PVT, COR_PVT.
fc_rows.json: list of [account_id, fullcast_book, named_type] from the Fullcast accounts export (Google Sheet tab, e.g. FC_SEL_US); unassigned accounts carry the book 'Unassigned'.
Output: one summary row plus one row per book. Merge into the published compare_rows file by dropping the run's old rows and appending these.
Written Nov 13 from the COR US run3 and SEL US run6 builds (the script used before was not saved)."""
import csv, collections, json, sys, os, statistics as st
a_ = sys.argv[1:]
D, rk, PFX, FCF = a_[0].rstrip("/") + "/", a_[1], a_[2], a_[3]
OUT = a_[a_.index("--out") + 1] if "--out" in a_ else "compare_rows_" + rk.replace("/", "_") + ".json"
fc = {r[0]: r[1] for r in json.load(open(FCF))}
seg, it = rk.split("/")
S={r['book']:r for r in csv.DictReader(open(D+'engine_book_summary.csv'))}
E_=list(csv.DictReader(open(D+'engine_account_placement.csv')));eng={r['account_id']:r for r in E_}
lock={r['account_id']:r for r in csv.DictReader(open(D+f'{seg}_{it}_fullcast_lock_upload.csv'))}
a=json.load(open(D+'fullcast_audit.json'))['nodes']
H=collections.defaultdict(list)
for r in E_:
    if r['fy27_book'].startswith(PFX): H[(r['hierarchy_id'].split('|')[0],r['fy27_book'])].append(r)
fcs=collections.Counter()
for (h,b),rs in H.items():
    n=sum(1 for r in rs if fc.get(r['account_id'])==b)
    if n*2>=len(rs): fcs[b]+=1
f=lambda x:float(x or 0)
rows=[]
byfc=collections.defaultdict(set);byv=collections.defaultdict(set)
for k,b in fc.items(): byfc[b].add(k)
for k,r in eng.items(): byv[r['proposed_book']].add(k)
for b,(nid,n,bear,m) in a.items():
    e=S[b];fh=int(e['fy27_hierarchies']);vs=int(e['stays']);fs=fcs[b]
    vd=1-vs/fh if fh else None;fd=1-fs/fh if fh else None;cap=f(e['disruption_cap'])
    rows.append(dict(run_key=rk,rk_id=f'{rk}|book|{b}',kind='book',book=b,group=e['balance_group'],fy27_hierarchies=fh,vibe_stays=vs,fc_stays=fs,
      vibe_disruption=vd,fc_disruption=fd,cap=cap,vibe_within=(vd is None or vd<=cap+1e-9),fc_within=(fd is None or fd<=cap+1e-9),
      target_bear=f(e['target_bear']),bear_lo=f(e['bear_band_low']),bear_hi=f(e['bear_band_high']),vibe_bear=f(e['proposed_bear']),fc_bear=bear,
      target_accts=f(e['target_accounts']),acct_lo=f(e['accounts_band_low']),acct_hi=f(e['accounts_band_high']),vibe_accts=f(e['proposed_accounts']),fc_accts=n,
      same_book=len(byfc[b]&byv[b]),fc_only=len(byfc[b]-byv[b]),vibe_only=len(byv[b]-byfc[b])))
for r in rows:
    r['vibe_bear_vs_target']=r['vibe_bear']/r['target_bear']-1;r['fc_bear_vs_target']=r['fc_bear']/r['target_bear']-1
    r['vibe_bear_in_band']=r['bear_lo']<=r['vibe_bear']<=r['bear_hi'];r['fc_bear_in_band']=r['bear_lo']<=r['fc_bear']<=r['bear_hi']
    r['vibe_accts_in_band']=r['acct_lo']<=r['vibe_accts']<=r['acct_hi'];r['fc_accts_in_band']=r['acct_lo']<=r['fc_accts']<=r['acct_hi']
    r['gap']=abs(r['fc_bear']-r['vibe_bear'])
B=rows;BH=[r for r in B if r['vibe_disruption'] is not None]
base=[k for k,r in eng.items() if r['fy27_book'].startswith(PFX) and k in fc]
sb=lambda g:sum(1 for k in base if g(k)==eng[k]['fy27_book'])
bb=lambda g:sum(f(eng[k]['account_bear']) for k in base if g(k)==eng[k]['fy27_book'])/sum(f(eng[k]['account_bear']) for k in base)
hl=[k for k,r in eng.items() if r['outcome'].startswith('Hard lock')]
hard=[k for k,r in lock.items() if r['lock_type']=='Hard'];soft=[k for k,r in lock.items() if r['lock_type']=='Soft']
unl=[k for k in eng if k not in lock and k in fc]
summ=dict(run_key=rk,rk_id=f'{rk}|summary',kind='summary',books=len(B),books_with_hierarchies=len(BH),
 base_accounts=len(base),vibe_stay_accts=sb(lambda k:eng[k]['proposed_book']),fc_stay_accts=sb(lambda k:fc[k]),vibe_stay_bear_pct=bb(lambda k:eng[k]['proposed_book']),fc_stay_bear_pct=bb(lambda k:fc[k]),
 vibe_within_cap=sum(r['vibe_within'] for r in BH),fc_within_cap=sum(r['fc_within'] for r in BH),
 vibe_avg_disruption=st.mean(r['vibe_disruption'] for r in BH),fc_avg_disruption=st.mean(r['fc_disruption'] for r in BH),
 vibe_bear_in_band=sum(r['vibe_bear_in_band'] for r in B),fc_bear_in_band=sum(r['fc_bear_in_band'] for r in B),
 vibe_accts_in_band=sum(r['vibe_accts_in_band'] for r in B),fc_accts_in_band=sum(r['fc_accts_in_band'] for r in B),
 vibe_bear_sd_pct=st.pstdev([r['vibe_bear_vs_target'] for r in B]),fc_bear_sd_pct=st.pstdev([r['fc_bear_vs_target'] for r in B]),
 vibe_total_bear=sum(r['vibe_bear'] for r in B),fc_total_bear=sum(r['fc_bear'] for r in B),
 lock_rows=len(lock),hard_rows=len(hard),soft_rows=len(soft),vibe_hard_fixed=len(hl),hard_both=len(set(hl)&set(hard)),vibe_hard_only=len(set(hl)-set(hard)),
 soft_same_book=sum(1 for k in soft if eng[k]['proposed_book']==lock[k]['book_node']),soft_diff_book=sum(1 for k in soft if eng[k]['proposed_book']!=lock[k]['book_node']),
 unlocked_both=len(unl),unlocked_same=sum(1 for k in unl if fc[k]==eng[k]['proposed_book']),unassigned=sum(1 for b in fc.values() if b=='Unassigned'),
 fc_accounts_placed=sum(r['fc_accts'] for r in B),vibe_accounts_placed=sum(r['vibe_accts'] for r in B))
for k,v in summ.items(): print(k,v if not isinstance(v,float) else round(v,4))
print('engine flag within cap',sum(1 for b in S if S[b]['within_disruption_cap']=='True'),'of',len(S))
json.dump([summ]+B,open(OUT,'w'),separators=(',',':'),default=str)
