import sqlite3,json
c=sqlite3.connect('file:data/prices_daily.sqlite?mode=ro',uri=True); d={}
for t,s in c.execute("select ticker,cast(split as real) from daily_bars where day>'2022-12-31' and cast(split as real)>0"): d[t]=d.get(t,1)*s
json.dump(d,open('px.npz.splits.json','w')); print(len(d))
