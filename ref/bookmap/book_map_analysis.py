"""Book Map analysis (task #70), read-only suggestions. usage: book_map_analysis.py <segment.json> <dbx.csv> <out_dir> [--adj-from mm_us.json]
Cell = vertical x region. Supply per cell = unlocked in-scope BEAR by hierarchy's own vertical|acct geo + incoming + hard-lock BEAR of books mapped to the cell.
Avg = supply / books in cell. Greedy mover optimizer; geo adjacency + 50% vertical rule; FY27 AE books ineligible unless named."""
import sys, json, itertools, pandas as pd, numpy as np
seg=json.load(open(sys.argv[1])); dbx=sys.argv[2]; out=sys.argv[3]
adj=json.load(open(sys.argv[5]))["priorities"]["adjacency"] if len(sys.argv)>5 and sys.argv[4]=="--adj-from" else None
ADJ=adj or {"West":["Midwest","TOLA"],"Midwest":["West","TOLA","Northeast","Southeast"],"TOLA":["West","Midwest","Northeast","Southeast"],"Northeast":["Midwest","TOLA","Southeast"],"Southeast":["Midwest","TOLA","Northeast"]}
EXC=set(sys.argv[4].split(",")) if len(sys.argv)>4 and sys.argv[4]!="--adj-from" else set()
P=seg["params"]; V=seg["verticals"]["values"]; BC=seg["book_cells"]; HL=seg["hard_lock_rules"]["columns"]
d=pd.read_csv(dbx,header=1,low_memory=False); d.columns=[c.replace("\n"," ") for c in d.columns]
SEGC="Carving Account Book Segment (Account Id)"; B="Book: Name"; UP="Account: Ult Parent ID"
d["bear"]=pd.to_numeric(d["ASA New BEAR (Account Ext)"],errors="coerce").fillna(0)
d["hb"]=pd.to_numeric(d["ASA New BEAR: Hierarchy AGG (Account Ext)"],errors="coerce").fillna(0)
d["lock"]=False
for c in HL: d["lock"]|=d[c].notna()&(d[c].astype(str).str.strip()!="")
par=d[d["child/parent"]=="Parent"].drop_duplicates(UP).set_index(UP)
vert=par["AI Model Industry Archetype"].astype(str).str.strip()
inb=d[B].astype(str).str.contains(P["book_filter"])
ok=(d[SEGC]==P["fy28_segment"])&(d["billing_country"]==P["country"])
h=par[par[B].astype(str).str.contains(P["book_filter"])&(par[SEGC]==P["fy28_segment"])&(par["billing_country"]==P["country"])].copy()
h["vert"]=vert.reindex(h.index); h["hl"]=d[inb].groupby(UP).lock.any().reindex(h.index).fillna(False)
h["geo"]=h["FY27 Global Geography Segment"]; h=h[h.vert.isin(V)&h.geo.isin(set(v["region"] for v in BC.values()))]
h["cell"]=h.vert+"|"+h.geo
inc=d[ok&~inb].copy(); inc["vert"]=inc[UP].map(vert); inc=inc[inc.vert.isin(V)&inc["FY27 Global Geography Segment"].isin(set(h.geo))]
inc["cell"]=inc.vert+"|"+inc["FY27 Global Geography Segment"]
unl=h[~h.hl].groupby("cell").hb.sum().add(inc.groupby("cell").bear.sum(),fill_value=0)
books=pd.DataFrame({"book":list(BC),"vert":[BC[b]["vertical"] for b in BC],"reg":[BC[b]["region"] for b in BC],"type":[BC[b]["type"] for b in BC]}).set_index("book")
hb=h[h.hl].groupby(B).hb.sum(); books["hl_bear"]=hb.reindex(books.index).fillna(0)
hc=h.groupby(B).size(); books["hiers"]=hc.reindex(books.index).fillna(0)
# vertical share per book (hierarchy count) over all hierarchies incl. those out of cell, from own vertical
allv=par[par[B].astype(str).str.contains(P["book_filter"])&(par[SEGC]==P["fy28_segment"])&(par["billing_country"]==P["country"])]
allv=allv.assign(v=vert.reindex(allv.index))
share=allv.groupby([B,"v"]).size().unstack(fill_value=0); share=share.div(share.sum(1),axis=0)
agr=h.assign(inreg=(h.geo==h[B].map(books.reg))).groupby(B).inreg.mean()
books["free"]=(books.hiers==0)&books.type.str.contains("New|Overcarve",case=False)
books["eligible"]=books.free|books.index.isin(EXC)
cells=[f"{v}|{r}" for v in V for r in sorted(set(books.reg))]
tot_sup=unl.sum()+books.hl_bear.sum(); tot_books=len(books); AVG=tot_sup/tot_books
def stats(vm,rm):
    cur=pd.DataFrame({"c":pd.Series(vm)+"|"+pd.Series(rm),"hl":books.hl_bear}); g=cur.groupby("c")
    sup=unl.reindex(cells).fillna(0)+g.hl.sum().reindex(cells).fillna(0); n=g.size().reindex(cells).fillna(0)
    return pd.DataFrame({"books":n,"supply":sup,"avg":sup/n.replace(0,np.nan)}).assign(dev=lambda x:x.avg/AVG-1)
def cost(vm,rm):
    s=stats(vm,rm); return float((s.books*(s.dev.fillna(-1))**2).sum())
def allowed(b,vm,rm):
    o=[]
    for v in V:
        for r in [books.reg[b]]+ADJ.get(books.reg[b],[]):
            if (v,r)==(vm[b],rm[b]): continue
            if books.hiers[b]>0 and not (b in share.index and share.loc[b].get(v,0)>=0.5): continue
            o.append((v,r))
    return o
def optimize(elig):
    vm=books.vert.to_dict(); rm=books.reg.to_dict(); moves=[]; c=cost(vm,rm)
    while True:
        best=None
        for b in elig:
            if b in [m[0] for m in moves]: continue
            src=f"{vm[b]}|{rm[b]}"
            if stats(vm,rm).books[src]<=3: continue
            for v,r in allowed(b,vm,rm):
                v0,r0=vm[b],rm[b]; vm[b],rm[b]=v,r; c2=cost(vm,rm); vm[b],rm[b]=v0,r0
                if best is None or c2<best[0]: best=(c2,b,v,r)
        if not best or (c-best[0])/c<0.02: break
        moves.append((best[1],f"{vm[best[1]]}|{rm[best[1]]}",f"{best[2]}|{best[3]}",c,best[0])); vm[best[1]],rm[best[1]]=best[2],best[3]; c=best[0]
    return moves,vm,rm
base=stats(books.vert.to_dict(),books.reg.to_dict())
res={"avg_bear_per_book":AVG,"books":tot_books,"baseline":base.round(4).reset_index().rename(columns={"index":"cell"}).to_dict("records"),"baseline_worst":float(base.dev.abs().max()),"adjacency":ADJ}
def run(name,elig):
    mv,vm,rm=optimize(elig); a=stats(vm,rm)
    res[name]={"n_moves":len(mv),"after_worst":float(a.dev.abs().max()),"after":a.round(4).reset_index().to_dict("records"),
     "moves":[dict(book=b,type=books.type[b],frm=f,to=t,hiers=int(books.hiers[b]),hl_bear=round(float(books.hl_bear[b])),own_vertical_share=float(share.loc[b].get(t.split("|")[0],0)) if b in share.index else None,
        acct_in_target_region=float(agr.get(b,np.nan)) if b in agr.index else None) for b,f,t,_,_ in mv]}
free=[b for b in books.index if books.free[b]]; run("free_books_only",free)
run("eligible_books",[b for b in books.index if books.eligible[b]])
run("any_book_info_only",list(books.index))
json.dump(res,open(out+"/book_map_analysis.json","w"),indent=1,default=float)
print("books",tot_books,"avg",round(AVG),"free books",len(free),"eligible",int(books.eligible.sum()))
print("baseline worst gap",round(res["baseline_worst"]*100,1)); print(base.round(3).to_string())
for k in ("free_books_only","any_book_info_only"):
    print(k,res[k]["n_moves"],"moves -> worst",round(res[k]["after_worst"]*100,1))
    for m in res[k]["moves"]: print("  ",m)
