import csv,io,json,glob,re,sys
import make_yutai as Y
csv.field_size_limit(10**9)
L={}
for f in glob.glob('edinet/y-[0-9].json'):L.update(json.load(open(f))['list'])
want=['3382','7203','2702','2503','7643','9983','2914']
ks=[k for k in want if k in L]+[k for i,k in enumerate(sorted(L)) if i%38==5]
out={}
for c in ks[:45]:
    z=Y.get(L[c][1],5);o=[]
    if z:
        R=[r for m in z.namelist() if 'jpcrp' in m and m.endswith('.csv') for r in csv.reader(io.StringIO(z.read(m).decode('utf-16')),delimiter='\t') if len(r)>2]
        for r in R:
            v=Y.half(r[-1])
            if re.search('(プライム|スタンダード|グロース|プレミア|メイン|ネクスト|アンビシャス|本則)',v) and len(v)<4000 or 'IssuedShares' in r[0] and 'TextBlock' in r[0]:
                k=re.search('(プライム|スタンダード|グロース|プレミア|メイン|ネクスト|アンビシャス|本則)',v);p=k.start() if k else v.find('取引所')
                o.append([r[0],v[max(0,p-60):p+60]])
            if 'http' in v or 'ｈｔｔｐ' in r[-1]:
                for k in re.finditer(r'https?:',v):o.append(['URL '+r[0][:70],v[max(0,k.start()-30):k.start()+80]])
    out[c]=o[:14];print(c,len(o),flush=True)
json.dump(out,open('t_mk.json','w'),ensure_ascii=False,indent=0)
