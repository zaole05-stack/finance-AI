"""Sagen Kursmuster die weitere Entwicklung voraus?  Regeln festgelegt VOR dem ersten Lauf.

Daten      Yahoo-Tageskurse (nur Eroeffnung/Schluss), Signale 2005-2022. 2023+ bleibt unberuehrt.
Universum  damaliger Kurs >= 5 USD, 252 Tage Historie, hoechstens 20 % Tage ohne Kursaenderung (60 Tage).
Einstieg   Eroeffnung des Tages NACH dem Signal, Ausstieg Schluss nach 5/20/60 Handelstagen.
Mass 1     Mehrrendite gegen alle zulaessigen Aktien am selben Tag ("roh").
Mass 2     Mehrrendite gegen Aktien am selben Tag mit aehnlicher 20-Tage-Rendite (5 Gruppen),
           120-Tage-Rendite davor (3) und Schwankung (3) ("bereinigt"): Was bringt die FORM?
Statistik  t-Wert mit Kalenderquartalen als Cluster. Entdeckung 2005-2013, Bestaetigung 2014-2022.
Bestanden  bereinigt |t|>3 in der Entdeckung und gleiches Vorzeichen mit |t|>2 in der Bestaetigung,
           am Haupthorizont (5 Tage fuer Kerzen/Spruenge/Luecken, sonst 20).
Handelbar  zusaetzlich |Mehrrendite| > 1 % (Projektkosten 0,5 % Slippage je Seite).
Renditen bei -100 %/+100 % gekappt (Datenfehler). 5-Punkt-Muster nach Lo/Mamaysky/Wang (2000),
mit festem Kern (+-3 Tage) statt Kreuzvalidierung; ein Extrempunkt gilt erst 4 Tage spaeter als bekannt.
"""
import sys, time, json, numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
K=np.exp(-0.5*(np.arange(-3,4)/1.5)**2); K/=K.sum()
P={ # Name: (behauptete Richtung, Haupthorizont)
'52W-Hoch-Ausbruch':(1,20),'52W-Tief-Bruch':(-1,20),'Golden Cross 50/200':(1,20),'Death Cross 50/200':(-1,20),
'Bullenflagge':(1,20),'Baerenflagge':(-1,20),
'SKS (Kopf-Schulter)':(-1,20),'SKS + Nackenbruch':(-1,20),'inverse SKS':(1,20),'inverse SKS + Nackenbruch':(1,20),
'Doppeltop':(-1,20),'Doppeltop + Bruch':(-1,20),'Doppelboden':(1,20),'Doppelboden + Bruch':(1,20),
'Dreieck Top':(-1,20),'Dreieck Boden':(1,20),'Dreieck Ausbruch oben':(1,20),'Dreieck Ausbruch unten':(-1,20),
'Rechteck Top':(-1,20),'Rechteck Boden':(1,20),'Verbreiterung Top':(-1,20),'Verbreiterung Boden':(1,20),
'Engulfing bullisch':(1,5),'Engulfing baerisch':(-1,5),'3 weisse Soldaten':(1,5),'3 schwarze Kraehen':(-1,5),
'Kursluecke oben >5%':(1,5),'Kursluecke unten >5%':(-1,5),
'Absturz 5 Tage >2,5 Sigma':(1,5),'Sprung 5 Tage >2,5 Sigma':(-1,5)}
N=list(P); IX={n:i for i,n in enumerate(N)}
def first(b,gap):
    """Nur das erste Signal, danach `gap` Tage Sperre."""
    out=[];last=-10**9
    for i in np.flatnonzero(b):
        if i-last>gap: out.append(i); last=i
    return out
def near(v,tol): m=sum(v)/len(v); return all(abs(x-m)<=tol*m for x in v)
def detect(a):
    o,c=a; n=len(c); ev=[]
    if n<300: return ev
    s=pd.Series(c); add=lambda k,idx:ev.extend((IX[k],int(i)) for i in idx)
    with np.errstate(all='ignore'):
        pmax=s.rolling(252).max().shift(1).values; pmin=s.rolling(252).min().shift(1).values
        add('52W-Hoch-Ausbruch',first(c>pmax,20)); add('52W-Tief-Bruch',first(c<pmin,20))
        d=(s.rolling(50).mean()-s.rolling(200).mean()).values; dp=np.r_[np.nan,d[:-1]]
        add('Golden Cross 50/200',first((d>0)&(dp<=0),20)); add('Death Cross 50/200',first((d<0)&(dp>=0),20))
        # Flagge: Mast >=15 % in 10 Tagen, dann 7 Tage enge Pause (hoechstens 1/2 Mast zurueck), dann Ausbruch
        L=lambda k:np.r_[np.full(k,np.nan),c[:-k]]
        hi=s.shift(1).rolling(8).max().values; lo=s.shift(1).rolling(8).min().values; top=L(8); base=L(18)
        add('Bullenflagge',first((top/base>=1.15)&(hi<=top*1.03)&(lo>=top-(top-base)/2)&(c>hi),20))
        add('Baerenflagge',first((top/base<=0.85)&(lo>=top*0.97)&(hi<=top+(base-top)/2)&(c<lo),20))
        r=np.r_[np.nan,np.log(c[1:]/c[:-1])]; sd=pd.Series(r).rolling(60).std().shift(5).values
        r5=np.log(c/L(5)); z=r5/(sd*np.sqrt(5))
        add('Absturz 5 Tage >2,5 Sigma',first(z<-2.5,5)); add('Sprung 5 Tage >2,5 Sigma',first(z>2.5,5))
        o1=np.r_[np.nan,o[:-1]]; c1=L(1); g=o/c1-1
        add('Kursluecke oben >5%',first((g>.05)&(c>=o),5)); add('Kursluecke unten >5%',first((g<-.05)&(c<=o),5))
        body=np.abs(c/o-1); big=body>sd*.5; r5p=np.r_[np.nan,r5[:-1]]
        add('Engulfing bullisch',first((c1<o1)&(c>o)&(o<=c1)&(c>=o1)&big&(r5p<0),5))
        add('Engulfing baerisch',first((c1>o1)&(c<o)&(o>=c1)&(c<=o1)&big&(r5p>0),5))
        w=(c>o)&big&(c>c1); b=(c<o)&big&(c<c1); S1=lambda x,k:np.r_[np.zeros(k,bool),x[:-k]]
        add('3 weisse Soldaten',first(w&S1(w,1)&S1(w,2),5)); add('3 schwarze Kraehen',first(b&S1(b,1)&S1(b,2),5))
    m=np.full(n,np.nan); m[3:-3]=np.convolve(c,K,'valid')
    q=m[1:-1]; T=np.flatnonzero((q>m[:-2])&(q>=m[2:]))+1; B=np.flatnonzero((q<m[:-2])&(q<=m[2:]))+1
    E=sorted([(int(i),1) for i in T]+[(int(i),-1) for i in B])
    X=[(i,k,float((max if k==1 else min)(c[i-1:i+2]))) for i,k in E]
    block={}
    def hit(k,t,gap=20):
        if t<n and t-block.get(k,-10**9)>gap: block[k]=t; ev.append((IX[k],t)); return True
        return False
    def brk(k,t,level,up,days=20):
        for u in range(t,min(n,t+days)):
            if (c[u]>level) if up else (c[u]<level): hit(k,u); return
    for j in range(4,len(X)):
        t=X[j][0]+4                       # Glaettung bei i+1 braucht Kurse bis i+4
        if t>=n: continue
        w5=X[j-4:j+1]
        if any(w5[x][1]==w5[x+1][1] for x in range(4)): continue
        if t-w5[0][0]<=42:
            e1,e2,e3,e4,e5=(x[2] for x in w5)
            if w5[0][1]==1:
                if e3>e1 and e3>e5 and near((e1,e5),.015) and near((e2,e4),.015):
                    if hit('SKS (Kopf-Schulter)',t): brk('SKS + Nackenbruch',t,min(e2,e4),False)
                if e1<e3<e5 and e2>e4: hit('Verbreiterung Top',t)
                if e1>e3>e5 and e2<e4:
                    if hit('Dreieck Top',t): tri(c,n,t,e5,e4,hit)
                if near((e1,e3,e5),.0075) and near((e2,e4),.0075) and min(e1,e3,e5)>max(e2,e4): hit('Rechteck Top',t)
            else:
                if e3<e1 and e3<e5 and near((e1,e5),.015) and near((e2,e4),.015):
                    if hit('inverse SKS',t): brk('inverse SKS + Nackenbruch',t,max(e2,e4),True)
                if e1>e3>e5 and e2<e4: hit('Verbreiterung Boden',t)
                if e1<e3<e5 and e2>e4:
                    if hit('Dreieck Boden',t): tri(c,n,t,e4,e5,hit)
                if near((e1,e3,e5),.0075) and near((e2,e4),.0075) and max(e1,e3,e5)<min(e2,e4): hit('Rechteck Boden',t)
        i,k,v=X[j]
        for x in range(j-2,-1,-1):        # Doppeltop/-boden: Abstand 22-60 Tage, dazwischen kein extremerer Punkt
            i0,k0,v0=X[x]
            if i-i0>60: break
            if k0!=k or i-i0<22 or not near((v,v0),.015): continue
            seg=c[i0+2:i-1]
            if k==1 and seg.max()<=max(v,v0):
                if hit('Doppeltop',t): brk('Doppeltop + Bruch',t,seg.min(),False)
                break
            if k==-1 and seg.min()>=min(v,v0):
                if hit('Doppelboden',t): brk('Doppelboden + Bruch',t,seg.max(),True)
                break
    return ev
def tri(c,n,t,up,dn,hit):
    for u in range(t,min(n,t+20)):
        if c[u]>up: hit('Dreieck Ausbruch oben',u); return
        if c[u]<dn: hit('Dreieck Ausbruch unten',u); return
def cl(x,g):
    """Mittel und t-Wert, Cluster = Quartal."""
    k=len(x)
    if k<30: return np.nan,np.nan
    m=x.mean(); s=np.bincount(g,x-m); u=np.unique(g).size
    return m,m/np.sqrt((s**2).sum()*u/(u-1))*k
def main(path,out):
    t0=time.time(); z=np.load(path); tk=z['t']; f=(z['c']>0)&(z['a']>0)&(z['o']>0)
    tk=tk[f]; day=z['d'][f]; o,c,a,sp=(z[k][f] for k in 'ocas')
    late=json.load(open(path+'.splits.json'))
    ud,cnt=np.unique(day,return_counts=True); cal=ud[cnt>200]; f=np.isin(day,cal); tk,day,o,c,a,sp=(x[f] for x in (tk,day,o,c,a,sp))
    names,st=np.unique(tk,return_index=True); en=np.r_[st[1:],len(tk)]; keep=en-st>=300; names,st,en=names[keep],st[keep],en[keep]
    D,M=len(cal),len(names); row=np.searchsorted(cal,day); ao=o*a/c
    f4=lambda:np.full((D,M),np.nan,'f4'); C,O,R20,R120,V=f4(),f4(),f4(),f4(),f4(); U=np.zeros((D,M),bool); H=(5,20,60); F={h:f4() for h in H}
    for j,(x,y) in enumerate(zip(st,en)):
        r=row[x:y]; cc=a[x:y]; oo=ao[x:y]; n=y-x; s=sp[x:y]; s=np.where(s>0,s,1.)
        fac=np.r_[np.cumprod(s[::-1])[::-1][1:],1.]*late.get(names[j].decode(),1.); raw=c[x:y]*fac
        ps=pd.Series(cc); lr=np.log(ps).diff(); zero=(lr.abs()<1e-9).rolling(60).mean().values
        U[r,j]=(raw>=5)&(np.arange(n)>=252)&(zero<=.2)
        R20[r,j]=ps.pct_change(20).values; R120[r,j]=(ps.shift(20)/ps.shift(120)-1).values; V[r,j]=lr.rolling(60).std().values
        for h in H:
            e=np.minimum(np.arange(n)+h,n-1); v=np.full(n,np.nan); v[:-1]=cc[e[:-1]]/oo[1:]-1
            # Reihe endet am Datenrand -> kein Ergebnis; endet sie frueher (Delisting) -> letzter Kurs
            if r[-1]>=D-5: v[np.arange(n)+h>n-1]=np.nan
            F[h][r,j]=np.clip(v,-1,1)
    y0=np.datetime64('2005-01-01').astype('datetime64[D]').astype(int); U[cal<y0]=False
    print('Matrix',D,M,'zulaessig je Tag',int(U.sum(1)[cal>=y0].mean()),round(time.time()-t0),'s',flush=True)
    with ProcessPoolExecutor(4) as p: evs=list(p.map(detect,[(ao[x:y],a[x:y]) for x,y in zip(st,en)],chunksize=50))
    e=np.array([(k,row[st[j]+i],j) for j,l in enumerate(evs) for k,i in l]); e=e[U[e[:,1],e[:,2]]]
    print('Ereignisse',len(e),round(time.time()-t0),'s',flush=True)
    # Kontrollzellen je Tag
    cell=np.full((D,M),-1,'i2')
    for d in range(D):
        u=np.flatnonzero(U[d])
        if len(u)<100: U[d]=False; continue
        qq=lambda v,k:np.minimum((np.argsort(np.argsort(np.nan_to_num(v)))*k)//len(v),k-1)
        cell[d,u]=qq(R20[d,u],5)*9+qq(R120[d,u],3)*3+qq(V[d,u],3)
    dt=cal.astype('datetime64[D]'); mon=dt.astype('datetime64[M]').astype(int); qtr=mon//3; yr=mon//12+1970
    rng=np.random.default_rng(1); res=[]
    plc=e.copy()                          # Placebo: gleiche Tage, zufaellige zulaessige Aktie
    for d in np.unique(e[:,1]):
        q=np.flatnonzero(e[:,1]==d) if False else None
    od=np.argsort(plc[:,1],kind='stable'); b=np.flatnonzero(np.r_[True,np.diff(plc[od,1])>0,True])
    for x,y in zip(b,b[1:]):
        u=np.flatnonzero(U[plc[od[x],1]]); plc[od[x:y],2]=rng.choice(u,y-x) if len(u) else -1
    for h in H:
        G=np.where(U,F[h],np.nan); ok=~np.isnan(G); G0=np.where(ok,G,0.)
        mu=G0.sum(1)/np.maximum(ok.sum(1),1); md=np.array([np.median(G[d][ok[d]]) if ok[d].any() else np.nan for d in range(D)])
        key=(np.arange(D)[:,None]*45+cell)[ok]; cs=np.bincount(key,G[ok],D*45); cn=np.bincount(key,minlength=D*45)
        up=(G>0).sum()/ok.sum()
        for lab,ee in (('echt',e),('placebo',plc)):
            for k,nm in enumerate(N):
                q=ee[(ee[:,0]==k)&(ee[:,2]>=0)]; di,j=q[:,1],q[:,2]; v=G[di,j]; g=~np.isnan(v); di,j,v=di[g],j[g],v[g].astype(float)
                ck=di*45+cell[di,j]; g=cn[ck]>=5; di,v,ck=di[g],v[g],ck[g]
                raw=v-mu[di]; adj=v-(cs[ck]-v)/(cn[ck]-1) if lab=='echt' else v-cs[ck]/cn[ck]
                w={'art':lab,'muster':nm,'h':h,'n':len(v),'steigt':(v>0).mean(),'basis_steigt':up,'schlaegt_median':(v>md[di]).mean()}
                for pn,mask in (('alle',yr[di]>0),('E',yr[di]<=2013),('B',yr[di]>=2014)):
                    for mn,x in (('roh',raw),('adj',adj)): w[f'{mn}_{pn}'],w[f't_{mn}_{pn}']=cl(x[mask],qtr[di[mask]]-qtr[0])
                    w[f'n_{pn}']=int(mask.sum())
                res.append(w)
    r=pd.DataFrame(res); r.to_csv(out,index=False); print('fertig',round(time.time()-t0),'s')
if __name__=='__main__': main(*sys.argv[1:])
