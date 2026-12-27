import sys, numpy as np, pandas as pd
D=sys.argv[1]
e=pd.read_csv(D+'/shiller_extended_monthly.csv',parse_dates=['date'],index_col='date')
A=pd.read_csv(D+'/bears_realTR_zigzag20.csv')
def regime(r):
    i,i0=r.infl_peak,r.infl_peak_12mago
    if i<0: return '1 <0'
    if i<0.03: return '2 0-3'
    if i<0.05: return '3 3-5'
    return '4 >=5 rising' if i>i0 else '5 >=5 falling'
A['cpi_regime']=A.apply(regime,axis=1)
def summ(g):
    return pd.Series(dict(n=len(g),depth_mean=g.depth_rTR.mean(),depth_med=g.depth_rTR.median(),depth_min=g.depth_rTR.min(),depth_max=g.depth_rTR.max(),
      mtt_mean=g.m_to_trough.mean(),mtt_med=g.m_to_trough.median(),
      recRTR_mean=g.rec_rTR.mean(),recRTR_med=g.rec_rTR.median(),recRTR_min=g.rec_rTR.min(),recRTR_max=g.rec_rTR.max(),
      recNomP_mean=g.rec_nomP.mean(),recNomP_med=g.rec_nomP.median(),
      peaks=' '.join(g.peak.str[:4])))
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
out=[]
for col in ['NBER','JSTcrisis','cpi_regime']:
    t=A.groupby(col).apply(summ, include_groups=False); t.insert(0,'split',col); print(t.round(3).to_string()); out.append(t.reset_index().rename(columns={col:'group'}))
print('ALL',summ(A).drop('peaks').astype(float).round(3).to_dict())
post45=A[A.peak>='1946']; print('POST1945', summ(post45).drop('peaks').astype(float).round(3).to_dict()); print('PRE1946', summ(A[A.peak<'1946']).drop('peaks').astype(float).round(3).to_dict())
pd.concat(out).to_csv(D+'/baserates_bears_by_split.csv',index=False)
A.to_csv(D+'/bears_realTR_zigzag20.csv',index=False)
# ---- forward returns ----
r=e.rTR; f12=r.shift(-12)/r-1; f120=(r.shift(-120)/r)**(1/10)-1
X=pd.DataFrame({'CAPE':e.CAPE,'f1':f12,'f10':f120,'infl':e.infl})
X=X[X.CAPE.notna()]
def st(s):
    s=s.dropna(); return pd.Series(dict(n=len(s),mean=s.mean(),median=s.median(),std=s.std(),p10=s.quantile(.1),p90=s.quantile(.9),min=s.min(),max=s.max(),share_neg=(s<0).mean()))
X['q']=pd.qcut(X.CAPE,5,labels=['Q1','Q2','Q3','Q4','Q5'])
print('quintile edges',pd.qcut(X.CAPE,5,retbins=True)[1].round(2), 'sample',X.index[0].date(),X.index[-1].date())
rows=[]
for h in ['f1','f10']:
    for q,g in X.groupby('q',observed=True):
        s=st(g[h]); s['h']=h; s['bucket']=q; s['cape_range']=f'{g.CAPE.min():.1f}-{g.CAPE.max():.1f}'; s['indep_windows']=round(s.n/ (12 if h=="f1" else 120),1); rows.append(s)
    for lab,m in [('CAPE>=30',X.CAPE>=30),('CAPE>=35',X.CAPE>=35)]:
        s=st(X.loc[m,h]); s['h']=h; s['bucket']=lab; s['cape_range']=''; s['indep_windows']=round(s.n/(12 if h=="f1" else 120),1); rows.append(s)
Q=pd.DataFrame(rows); print(Q.round(3).to_string()); Q.to_csv(D+'/baserates_cape_quintiles.csv',index=False)
# expanding-window (no look-ahead) quintile: rank of CAPE vs history since 1881, requires 20y history
pr=[]
vals=X.CAPE.values
for i in range(len(X)):
    pr.append(np.nan if i<240 else (vals[:i+1]<=vals[i]).mean())
X['pr']=pr; X['qe']=pd.cut(X.pr,[0,.2,.4,.6,.8,1.0001],labels=['Q1','Q2','Q3','Q4','Q5'])
rows=[]
for h in ['f1','f10']:
    for q,g in X.groupby('qe',observed=True):
        s=st(g[h]); s['h']=h; s['bucket']=q; rows.append(s)
E=pd.DataFrame(rows); print('EXPANDING (real-time) quintiles from 1901'); print(E.round(3).to_string()); E.to_csv(D+'/baserates_cape_quintiles_expanding.csv',index=False)
# CPI regime unconditional
def reg2(i,i0):
    if pd.isna(i): return np.nan
    if i<0: return '1 <0'
    if i<0.03: return '2 0-3'
    if i<0.05: return '3 3-5'
    if pd.isna(i0): return np.nan  # 1872: kein Vorjahreswert, Richtung unbekannt
    return '4 >=5 rising' if i>i0 else '5 >=5 falling'
X['infl0']=e.infl.shift(12).reindex(X.index)
X['reg']=[reg2(a,b) for a,b in zip(X.infl,X.infl0)]
rows=[]
for per,lo in [('1872-2026','1872'),('1914-2026','1914')]:
  Y=e.loc[lo:].copy(); Y['f1']=f12; Y['f10']=f120; Y['reg']=[reg2(a,b) for a,b in zip(Y.infl,e.infl.shift(12).loc[lo:])]
  for h in ['f1','f10']:
    for q,g in Y.groupby('reg'):
        s=st(g[h]); s['period']=per; s['h']=h; s['bucket']=q; rows.append(s)
C=pd.DataFrame(rows); print(C.round(3).to_string()); C.to_csv(D+'/baserates_cpi_regime_forward.csv',index=False)
print('current CAPE', X.CAPE.iloc[-1], 'percentile full', (X.CAPE<=X.CAPE.iloc[-1]).mean().round(3), 'infl last', e.infl.iloc[-1].round(4), e.infl.shift(12).iloc[-1].round(4))
print('max CAPE', X.CAPE.max(), X.CAPE.idxmax().date())
# near misses monthly
for a,b in [('1990-06','1990-11'),('1998-06','1998-10'),('2018-08','2019-01'),('2020-01','2020-05'),('2025-01','2025-05'),('1980-01','1980-05'),('1976-09','1978-04'),('2011-04','2011-11'),('1966-01','1966-11'),('2026-09','2026-12')]:
    s=e.loc[a:b]
    for c in ['P','rTR']:
        pk=s[c].loc[:s[c].idxmin()].idxmax(); print(a,c,'peak',pk.date(),'trough',s[c].idxmin().date(),round(s[c].min()/s[c].loc[pk]-1,3))
