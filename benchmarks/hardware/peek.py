import json,sys,statistics as st,collections
for p in sys.argv[1:]:
  for l in open(f'raw/{p}.jsonl'):
    d=json.loads(l); g=collections.defaultdict(list)
    for r in d['rows']:
        if r['event']=='frame': g[r['block'],r['tag']].append(r)
    B={r['block']:r for r in d['rows'] if r['event']=='block'}
    if d['stage']!='COMPLETED': print('!!',d['name'],d['stage'],d['message'])
    for (b,t),rs in g.items():
        s=[r['s'] for r in rs if not r['first']] or [0]; f=[r['s'] for r in rs if r['first']]
        k=B.get(b,{})
        print(f"{d['name'][:34]:34} {b:28} {t:9} n{len(s):4} med {st.median(s):7.2f} max {max(s):7.2f} first {f} sync {st.median([r.get('sync_s',0) for r in rs]):.2f} spl {rs[-1]['last_sample']} gpu {k.get('gpu_util')} cpu {k.get('cpu_cores')} ram {k.get('ram_mb')} vram {k.get('vram_mb')} {k.get('codes')}")
