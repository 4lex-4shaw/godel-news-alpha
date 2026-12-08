import requests,time,json,collections,sys
def q(query,s,e,mode='artlist',**kw):
    for i in range(5):
        time.sleep(6)
        r=requests.get('https://api.gdeltproject.org/api/v2/doc/doc',params=dict(query=query,mode=mode,format='json',maxrecords=250,sort='datedesc',startdatetime=s,enddatetime=e,**kw),timeout=90)
        if r.status_code==200:
            try: return r.json()
            except Exception: return {'err':r.text[:150]}
        if r.status_code!=429: return {'err':f'{r.status_code} {r.text[:100]}'}
    return {'err':'429'}
out={}
for name,qs in [('TTWO','"Take-Two Interactive"'),('ASML','ASML'),('LLY','"Eli Lilly"')]:
    for y in [2021,2022,2023,2024,2025,2026]:
        s=f'{y}1101000000' if y==2021 else f'{y}0301000000'; e=f'{y}1201000000' if y==2021 else f'{y}0401000000'
        j=q(qs,s,e)
        a=j.get('articles',[])
        c=collections.Counter(x['language'] for x in a)
        print(name,y,s[:8],len(a),dict(c.most_common(6)),j.get('err',''),flush=True)
        out[f'{name}_{y}']=a
json.dump(out,open('scratch/gdelt_probe.json','w'))
