"""One-off, read-only: fetch a user's latest tweets from TwitterAPI.io (public data)."""
import json
import os
import sys

import requests

r = requests.get("https://api.twitterapi.io/twitter/user/last_tweets", params={"userName": sys.argv[1]},
                 headers={"X-API-Key": os.environ["TWITTERAPI_IO_KEY"]}, timeout=30)
d = r.json()
tw = (d.get("data") or {}).get("tweets") or d.get("tweets") or []
json.dump([{k: t.get(k) for k in ("url", "createdAt", "text", "viewCount", "likeCount", "isReply")} | {
    "quoted": (t.get("quoted_tweet") or {}).get("url") if t.get("quoted_tweet") else None} for t in tw[:40]],
          open(sys.argv[2], "w"), indent=1)
