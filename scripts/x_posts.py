"""One-off, read-only: list each handle's tweets since a date (quotes and replies included).

Usage: python scripts/x_posts.py handles.txt out.json   (handles.txt: "since=YYYY-MM-DD" on line 1, then one handle per line)
"""
import json
import os
import sys

import requests

lines = [x.strip() for x in open(sys.argv[1]) if x.strip()]
since = lines[0].split("=", 1)[1]
out = {}
for h in lines[1:]:
    if h.startswith("u="):
        r = requests.get("https://api.twitterapi.io/twitter/user/info", timeout=30,
                         headers={"X-API-Key": os.environ["TWITTERAPI_IO_KEY"]}, params={"userName": h[2:]})
        d = (r.json().get("data") or {}) if r.ok else {}
        out[h] = {"location": d.get("location"), "name": d.get("name"), "error": "" if r.ok else r.text[:200]}
        continue
    if h.startswith("ids="):
        r = requests.get("https://api.twitterapi.io/twitter/tweets", timeout=30,
                         headers={"X-API-Key": os.environ["TWITTERAPI_IO_KEY"]}, params={"tweet_ids": h[4:]})
        out[h] = [{"url": t.get("url"), "author": (t.get("author") or {}).get("userName"), "quoted": (t.get("quoted_tweet") or {}).get("id"), "created": t.get("createdAt"),
                   "text": (t.get("text") or "")[:400], "entities_urls": [u.get("expanded_url") for u in
                   ((t.get("entities") or {}).get("urls") or [])]} for t in r.json().get("tweets") or []] if r.ok else {"error": r.text[:200]}
        continue
    r = requests.get("https://api.twitterapi.io/twitter/tweet/advanced_search", timeout=30,
                     headers={"X-API-Key": os.environ["TWITTERAPI_IO_KEY"]},
                     params={"query": h[2:] if h.startswith("q=") else f"from:{h} since:{since}", "queryType": "Latest"})
    if not r.ok:
        out[h] = {"error": f"{r.status_code} {r.text[:200]}"}
        continue
    out[h] = [{"url": t.get("url"), "created": t.get("createdAt"), "text": (t.get("text") or "")[:400],
               "in_reply_to": t.get("inReplyToId"), "quoted": (t.get("quoted_tweet") or {}).get("id"),
               "views": t.get("viewCount"), "urls": [u.get("expanded_url") for u in ((t.get("entities") or {}).get("urls") or [])]} for t in r.json().get("tweets") or []]
json.dump(out, open(sys.argv[2], "w"), indent=1)
