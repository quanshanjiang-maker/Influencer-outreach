import json,sys,re,concurrent.futures as cf,urllib.parse,requests
sites={str(i):u.strip() for i,u in enumerate(open(sys.argv[1]))}
H={"User-Agent":"Mozilla/5.0 (compatible; research-bot)"}
bad=re.compile(r'(\.png|\.jpg|\.webp|\.gif|\.svg|example\.|sentry|wixpress|domain\.com|email\.com|yourname|@2x|u003e|godaddy|cloudflare|placeholder)',re.I)
rx=re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,10}')
def get(u):
  try:
    r=requests.get(u,headers=H,timeout=12,allow_redirects=True)
    return r.url,r.text[:800000]
  except Exception: return u,''
def one(h,u):
  if not u: return h,[],''
  found={}
  base,html=get(u)
  pages=[(base,html)]
  links=set(re.findall(r'href=["\']([^"\']+)',html))
  cand=[l for l in links if re.search(r'(contact|about|work-with|sponsor|advertis|hire)',l,re.I)][:4]
  for l in cand:
    pages.append(get(urllib.parse.urljoin(base,l)))
  for pu,t in pages:
    t2=t.replace('&#64;','@').replace('[at]','@').replace('(at)','@')
    for m in rx.findall(t2):
      m=m.strip('.').lower()
      if bad.search(m): continue
      found.setdefault(m,pu)
  return h,sorted(found.items()),base
res={}
with cf.ThreadPoolExecutor(12) as ex:
  for h,f,b in ex.map(lambda kv:one(*kv),sites.items()):
    res[h]=f; 
    pass
json.dump(res,open("results.json","w"))
print(f"done: {sum(1 for v in res.values() if v)} sites with emails", file=sys.stderr)
