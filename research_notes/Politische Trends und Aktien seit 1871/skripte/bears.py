import sys, json, datetime as dt, numpy as np, pandas as pd
D = sys.argv[1]; OUT = sys.argv[2] if len(sys.argv)>2 else D
raw = pd.read_excel(D+'/ie_data_new.xls', sheet_name='Data', header=None, engine='xlrd').iloc[8:]
raw = raw[pd.to_numeric(raw[0], errors='coerce').notna()]
df = pd.DataFrame({'d':raw[0].astype(float),'P':raw[1].astype(float),'D':pd.to_numeric(raw[2],errors='coerce'),
  'CPI':raw[4].astype(float),'GS10':pd.to_numeric(raw[6],errors='coerce'),'rP':raw[7].astype(float),
  'rTR':raw[9].astype(float),'CAPE':pd.to_numeric(raw[12],errors='coerce')})
df['y']=df.d.astype(int); df['m']=((df.d-df.y)*100).round().astype(int)
df['date']=pd.to_datetime(dict(year=df.y,month=df.m,day=1)); df=df.set_index('date')
print('Shiller range', df.index[0].date(), df.index[-1].date(), 'rows', len(df))
# Die Korrekturen unten sind fest auf den Stand vom Dezember 2026 geschrieben (CPI Nov/Dez, Kurs Dez,
# Neuaufbau ab Sep 2026). Mit einer neueren Shiller-Datei wuerden sie echte Werte ueberschreiben.
if df.index[-1] != pd.Timestamp('2026-12-01'):
    sys.exit(f'ie_data endet {df.index[-1].date()}, erwartet 2026-12-01: Skript gilt nur fuer den Stand Dez 2026')
# --- extension / correction of last months ---
fr = pd.read_csv(D+'/cpi.csv', parse_dates=[0], index_col=0).iloc[:,0]
y = json.load(open(D+'/gspc.json'))['chart']['result'][0]
ys = pd.Series(y['indicators']['quote'][0]['close'], index=[dt.datetime.utcfromtimestamp(t).date() for t in y['timestamp']]).dropna()
ys.index=pd.to_datetime(ys.index)
mavg = ys.groupby(ys.index.to_period('M')).mean()
if pd.Period('2026-12') not in mavg.index or pd.Timestamp('2026-11-01') not in fr.index:
    sys.exit('gspc.json braucht Tageskurse aus Dez 2026 und cpi.csv den Nov-2026-Wert')
print('Yahoo monthly avg Oct/Nov/Dec26:', mavg.loc['2026-10':].round(2).to_dict(), 'Dec n days', (ys.index.to_period('M')==pd.Period('2026-12')).sum())
print('Shiller P Oct/Nov/Dec26', df.P.loc['2026-10':].round(2).tolist(), 'CPI', df.CPI.loc['2026-09':].tolist(), 'FRED CPIAUCNS', fr.loc['2026-09':].tolist())
ext = df.copy()
ext.loc['2026-11-01','CPI'] = fr.loc['2026-11-01']          # actual BLS value replaces Shiller estimate
ext.loc['2026-12-01','CPI'] = fr.loc['2026-11-01']          # Dec CPI not yet published -> carry Nov
ext.loc['2026-12-01','P'] = mavg[pd.Period('2026-12')]       # Dec avg of daily closes 1-23 Dec (Shiller: Dec 3 close only)
# dividends: Shiller D missing from Oct; extrapolate last monthly increment
lastD = df.D.dropna(); inc = lastD.iloc[-1]-lastD.iloc[-2]
for i,t in enumerate(ext.index[ext.D.isna() & (ext.index>lastD.index[-1])]): ext.loc[t,'D']=lastD.iloc[-1]+inc*(i+1)
# rebuild real TR & real price from Sep 2026 (last month with Shiller D) using Shiller's formula
base = pd.Timestamp('2026-09-01'); C0 = ext.CPI.iloc[-1]
ext['rP'] = ext.P*C0/ext.CPI; df['rP_s']=df.rP
idx = list(ext.index); k = idx.index(base)
rtr = ext.rTR.copy()*1.0
# rescale Shiller real TR to new CPI base (Shiller base = his last CPI)
rtr = rtr * (C0/df.CPI.iloc[-1])
for j in range(k+1,len(idx)):
    t,tp = idx[j],idx[j-1]
    rtr.iloc[j] = rtr.iloc[j-1]*((ext.P.iloc[j]+ext.D.iloc[j]/12)/ext.P.iloc[j-1])*(ext.CPI.iloc[j-1]/ext.CPI.iloc[j])
ext['rTR']=rtr
ext['nTR'] = ext.rTR*ext.CPI/C0
ext['infl'] = ext.CPI/ext.CPI.shift(12)-1
rec = pd.read_csv(D+'/usrec.csv', parse_dates=[0], index_col=0).iloc[:,0]
ext['rec'] = rec.reindex(ext.index).fillna(0)
JST = [1873,1893,1907,1930,1984,2007]
def zigzag(s, th=0.2):
    v=s.values; n=len(v); out=[]; mode='up'; pk=0; tr=0
    for i in range(1,n):
        if mode=='up':
            if v[i]>v[pk]: pk=i
            elif v[i]<=v[pk]*(1-th): mode='down'; tr=i
        else:
            if v[i]<v[tr]: tr=i
            elif v[i]>=v[tr]*(1+th): out.append((pk,tr)); mode='up'; pk=i
    if mode=='down': out.append((pk,tr))
    return out
def months(a,b): return (b.year-a.year)*12+b.month-a.month
def rec_time(s,pk,tr):
    lvl=s.iloc[pk]; after=s.iloc[tr:]; hit=after[after>=lvl]
    return (months(s.index[pk],hit.index[0]) if len(hit) else None)
def build(series_name):
    s=ext[series_name]; rows=[]
    for pk,tr in zigzag(s):
        P,T=s.index[pk],s.index[tr]
        sl=ext.loc[P:T]
        r=dict(peak=P.strftime('%Y-%m'),trough=T.strftime('%Y-%m'),
          depth_basis=s.iloc[tr]/s.iloc[pk]-1,
          depth_nomP=ext.P.loc[T]/ext.P.loc[P]-1, depth_rTR=ext.rTR.loc[T]/ext.rTR.loc[P]-1,
          depth_rP=ext.rP.loc[T]/ext.rP.loc[P]-1, depth_nTR=ext.nTR.loc[T]/ext.nTR.loc[P]-1,
          m_to_trough=months(P,T),
          rec_nomP=rec_time(ext.P,pk,tr), rec_rTR=rec_time(ext.rTR,pk,tr), rec_nTR=rec_time(ext.nTR,pk,tr),
          maxDD_rTR_window=(ext.rTR.loc[P:T].min()/ext.rTR.loc[P]-1),
          is_ATH=bool(s.iloc[pk]>=s.iloc[:pk+1].max()),
          CAPE_peak=ext.CAPE.loc[P], CAPE_trough=ext.CAPE.loc[T],
          infl_peak=ext.infl.loc[P], infl_peak_12mago=ext.infl.shift(12).loc[P], infl_trough=ext.infl.loc[T],
          GS10_peak=ext.GS10.loc[P], GS10_trough=ext.GS10.loc[T],
          NBER=bool(sl.rec.max()>0), NBER_months=int(sl.rec.sum()),
          JSTcrisis=any(P.year<=c<=T.year for c in JST))
        rows.append(r)
    return pd.DataFrame(rows)
A=build('rTR'); B=build('P')
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
for name,t in [('REAL TR',A),('NOMINAL PRICE',B)]:
    print('\n=====',name, len(t))
    print(t.round(3).to_string())
A.to_csv(OUT+'/bears_realTR_zigzag20.csv',index=False); B.to_csv(OUT+'/bears_nominalprice_zigzag20.csv',index=False)
ext.to_csv(OUT+'/shiller_extended_monthly.csv')
# ATH drawdown episodes (real TR) for comparison
s=ext.rTR; dd=s/s.cummax()-1
print('\nRealTR ATH drawdowns >=20%:')
inep=False
for t,v in dd.items():
    if not inep and v<=-0.2: inep=True; st=s.loc[:t].idxmax()
    if inep and v==0: print(st.date(), dd.loc[st:t].idxmin().date(), round(dd.loc[st:t].min(),3), 'recovered', t.date()); inep=False
if inep: print(st.date(), dd.loc[st:].idxmin().date(), round(dd.loc[st:].min(),3),'not recovered')
print('current dd rTR', round(dd.iloc[-1],4), 'nomP dd', round(ext.P.iloc[-1]/ext.P.cummax().iloc[-1]-1,4), 'CAPE last', ext.CAPE.dropna().iloc[-1])
