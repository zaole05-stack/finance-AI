import sys,pandas as pd
df=pd.read_csv(sys.argv[1]); df['date']=pd.to_datetime(df['date']) if not str(df['date'].iloc[0]).replace('.','').isdigit() else df['date']
s=df['rTR'].reset_index(drop=True)
def bears(v,th=0.2):
    res=[];pk=0;st='up';tr=0
    for i in range(len(v)):
        if st=='up':
            if v[i]>=v[pk]: pk=i
            if v[i]/v[pk]-1<=-th: st='dn';tr=i
        else:
            if v[i]<=v[tr]: tr=i
            if v[i]/v[tr]-1>=th: res.append((pk,tr));st='up';pk=i
    if st=='dn': res.append((pk,tr))
    return res
v=s.values
for pk,tr in bears(v):
    print(df['date'].iloc[pk],df['date'].iloc[tr],round((v[tr]/v[pk]-1)*100,1),'CAPE',round(df['CAPE'].iloc[pk],1) if pd.notna(df['CAPE'].iloc[pk]) else '-','infl',round(df['infl'].iloc[pk]*100,1) if pd.notna(df['infl'].iloc[pk]) else '-','rec',df['rec'].iloc[pk:tr+1].max())
