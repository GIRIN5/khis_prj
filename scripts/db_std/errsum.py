import json,sys,collections
n=json.load(open(sys.argv[1]))
u=collections.OrderedDict()
for k,v in n.items():
    for e in v.get('sqlerr',[]):
        key=e['err']
        u.setdefault(key,(k,e['sql']))
for e,(k,s) in u.items(): print('##',e,'  <-',k); print('   ',' '.join(s.split())[:500])
print(len(u))
