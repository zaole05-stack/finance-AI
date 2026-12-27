import sys, numpy as np, pandas as pd
f=sys.argv[1]
e=pd.read_csv(f,parse_dates=['date'],index_col='date')
def bears(s,th=0.2):
    # own implementation: track running max since last confirmed trough; a bear is confirmed when drop >=th;
    # trough = min until a rally of >=th from that min
    v=s.values; idx=s.index; res=[]; i=0; n=len(v)
    pk=0; state='up'
    for i in range(n):
        if state=='up':
            if v[i]>=v[pk]: pk=i
            if v[i]/v[pk]-1<=-th: state='dn'; tr=i
        else:
            if v[i]<=v[tr]: tr=i
            if v[i]/v[tr]-1>=th: res.append((pk,tr)); state='up'; pk=i
    if state=='dn': res.append((pk,tr))
    return res
def mon(a,b): return (b.year-a.year)*12+(b.month-a.month)
def rec(s,pk,tr):
    after=s.iloc[tr:]; hit=after[after>=s.iloc[pk]]
    return mon(s.index[pk],hit.index[0]) if len(hit) else None
rows=[]
for pk,tr in bears(e.rTR):
    P,T=e.index[pk],e.index[tr]
    rows.append(dict(peak=P.strftime('%Y-%m'),trough=T.strftime('%Y-%m'),rTR=round(e.rTR.iloc[tr]/e.rTR.iloc[pk]-1,3),
      nomP=round(e.P.loc[T]/e.P.loc[P]-1,3),mtt=mon(P,T),rec_rTR=rec(e.rTR,pk,tr),rec_nomP=rec(e.P,pk,tr),
      CAPE=round(e.CAPE.loc[P],1) if pd.notna(e.CAPE.loc[P]) else None,NBER=bool(e.rec.loc[P:T].max()>0)))
B=pd.DataFrame(rows); print(B.to_string()); print('n',len(B))
for k,g in B.groupby('NBER'): print('NBER',k,len(g),'mean',round(g.rTR.mean(),3),'median',round(g.rTR.median(),3),'recmed',g.rec_rTR.median())
# nominal-price bears 2020 check
s=e.P.loc['2019-12':'2020-08']; print('2020 nomP dd', round(s.min()/s.loc[:s.idxmin()].max()-1,3)); s=e.rTR.loc['2019-12':'2020-08']; print('2020 rTR dd', round(s.min()/s.loc[:s.idxmin()].max()-1,3))
# CPI regime: own computation of inflation from CPI column
infl=e.CPI/e.CPI.shift(12)-1; prev=infl.shift(12)
f1=e.rTR.shift(-12)/e.rTR-1; f10=(e.rTR.shift(-120)/e.rTR)**0.1-1
def lab(i,p):
    if np.isnan(i): return None
    if i<0: return '<0'
    if i<.03: return '0-3'
    if i<.05: return '3-5'
    if np.isnan(p): return None  # 1872: kein Vorjahreswert
    return '>=5 rising' if i>p else '>=5 falling'
R=pd.DataFrame({'reg':[lab(a,b) for a,b in zip(infl,prev)],'f1':f1,'f10':f10},index=e.index)
for lo in ['1872','1914']:
    X=R.loc[lo:]
    print('--',lo)
    for k,g in X.groupby('reg'):
        a=g.f1.dropna(); b=g.f10.dropna()
        print(k,'n1',len(a),'mean1',round(a.mean(),3),'med1',round(a.median(),3),'neg',round((a<0).mean(),2),'n10',len(b),'mean10',round(b.mean(),3))
print('last infl',round(infl.iloc[-1],4),'prev',round(prev.iloc[-1],4),'CPI Nov',e.CPI.loc['2026-11-01'],'Nov25',e.CPI.loc['2025-11-01'])
