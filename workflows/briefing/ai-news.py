#!/usr/bin/env python3
"""ai-news.py [hours=36] : print recent AI headlines from public RSS/Atom feeds, deduplicated, newest first."""
import sys,re,html,urllib.request,email.utils,datetime as dt
H=int(sys.argv[1]) if len(sys.argv)>1 else 36
FEEDS={"TechCrunch AI":"https://techcrunch.com/category/artificial-intelligence/feed/",
"The Verge AI":"https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
"HN (AI, 100+ pts)":"https://hnrss.org/frontpage?q=AI+OR+LLM+OR+Anthropic+OR+OpenAI+OR+Claude&points=100",
"Simon Willison":"https://simonwillison.net/atom/everything/",
"MIT Tech Review AI":"https://www.technologyreview.com/topic/artificial-intelligence/feed"}
now=dt.datetime.now(dt.timezone.utc); seen=set(); out=[]
def pdate(s):
    s=s.strip()
    try: return email.utils.parsedate_to_datetime(s)
    except Exception:
        try: return dt.datetime.fromisoformat(s.replace("Z","+00:00"))
        except Exception: return None
# Full browser UA: TechCrunch answers 403 to a bare "Mozilla/5.0". One retry absorbs transient network errors (URLError at 06:10).
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
import time
def fetch(u):
    for i in range(2):
        try: return urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,"Accept":"application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8"}),timeout=20).read().decode("utf-8","replace")
        except Exception:
            if i: raise
            time.sleep(5)
for name,u in FEEDS.items():
    try: x=fetch(u)
    except Exception as e: print(f"# {name}: unavailable ({e.__class__.__name__})"); continue
    for it in re.findall(r"<(?:item|entry)\b.*?</(?:item|entry)>",x,re.S)[:25]:
        t=re.search(r"<title[^>]*>(.*?)</title>",it,re.S); d=re.search(r"<(?:pubDate|published|updated)>(.*?)<",it,re.S)
        l=re.search(r"<link>(.*?)</link>",it,re.S) or re.search(r'<link[^>]*href="([^"]+)"',it)
        if not t: continue
        title=html.unescape(re.sub(r"<!\[CDATA\[|\]\]>|<[^>]+>","",t.group(1))).strip()
        when=pdate(d.group(1)) if d else None
        if when and (now-when).total_seconds()>H*3600: continue
        k=re.sub(r"\W+","",title.lower())[:60]
        if k in seen: continue
        seen.add(k); out.append((when or now,name,title,(l.group(1).strip() if l else "")))
for w,n,t,l in sorted(out,reverse=True): print(f"- [{w:%m-%d %H:%M}] ({n}) {t} | {l}")
