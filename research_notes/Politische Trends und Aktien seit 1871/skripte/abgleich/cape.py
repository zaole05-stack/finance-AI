import sys, pandas as pd
raw=pd.read_excel(sys.argv[1],sheet_name='Data',header=None,engine='xlrd').iloc[8:]
raw=raw[pd.to_numeric(raw[0],errors='coerce').notna()]
d=pd.DataFrame({'d':raw[0].astype(float),'P':raw[1].astype(float),'E':pd.to_numeric(raw[3],errors='coerce'),'CPI':raw[4].astype(float),'CAPE':pd.to_numeric(raw[12],errors='coerce')})
print(d.tail(4).to_string()); i=d.CAPE.idxmax(); print('max',d.loc[i].to_dict())
e=pd.read_csv(sys.argv[2],parse_dates=['date'],index_col='date')
pd_=d.P.iloc[-1]; print('Shiller Dec P',pd_,'ext Dec P',e.P.iloc[-1],'CAPE on Dec avg',round(d.CAPE.iloc[-1]*e.P.iloc[-1]/pd_,2))
# count independent >=5% rising episodes since 1914
infl=e.CPI/e.CPI.shift(12)-1; r=(infl>=.05)&(infl>infl.shift(12)); r=r.loc['1914':]
ep=(r & ~r.shift(1,fill_value=False)).sum(); print('episodes >=5 rising since 1914 (raw runs)',ep)
runs=[];start=None
for t,v in r.items():
    if v and start is None: start=t
    if not v and start is not None: runs.append((start,prev)); start=None
    prev=t
runs=[x for x in runs if (x[1]-x[0]).days>150]; print('runs >=6m',len(runs),[ (a.strftime('%Y-%m'),b.strftime('%Y-%m')) for a,b in runs])
