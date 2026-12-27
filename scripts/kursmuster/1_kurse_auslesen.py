"""Liest Tageskurse bis 31.12.2022 (2023+ bleibt zurueckgehalten) in Spalten-Arrays."""
import sqlite3, sys, time, numpy as np
from concurrent.futures import ProcessPoolExecutor
DB='file:data/prices_daily.sqlite?mode=ro'
OUT=sys.argv[1]
def part(a):
    lo,hi=a; c=sqlite3.connect(DB,uri=True)
    cur=c.execute("""select ticker, cast(julianday(day)-2440587.5 as int), cast(open as real), cast(close as real),
      cast(adj_close as real), cast(split as real) from daily_bars where rowid>=? and rowid<? and day>='2004-01-01' and day<='2022-12-31'""",(lo,hi))
    T=[];X=[]
    while r:=cur.fetchmany(200000):
        T.append(np.array([x[0] for x in r],dtype='S8')); X.append(np.array([x[1:] for x in r],dtype='f8'))
    return (np.concatenate(T),np.concatenate(X)) if T else None
if __name__=='__main__':
    t=time.time(); c=sqlite3.connect(DB,uri=True); m=c.execute('select max(rowid) from daily_bars').fetchone()[0]
    print('rows',m,flush=True); e=np.linspace(1,m+1,17).astype(int).tolist()
    with ProcessPoolExecutor(4) as p: R=[r for r in p.map(part,list(zip(e,e[1:]))) if r]
    T=np.concatenate([r[0] for r in R]); X=np.concatenate([r[1] for r in R])
    o=np.lexsort((X[:,0],T)); T=T[o];X=X[o]
    np.savez(OUT,t=T,d=X[:,0].astype('i4'),o=X[:,1],c=X[:,2],a=X[:,3],s=X[:,4])
    print(len(T),len(np.unique(T)),X[:,0].max(),time.time()-t)
