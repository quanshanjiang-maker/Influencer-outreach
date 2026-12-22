"""Read-only, free: Apify plan usage and public pricing of X/tweet actors. Starts no actor run."""
import json
import os
import sys

import requests

H = {"Authorization": "Bearer " + os.environ["APIFY_TOKEN"]}
B = "https://api.apify.com/v2/"
out = {"limits": requests.get(B + "users/me/limits", headers=H, timeout=30).json().get("data")}
me = requests.get(B + "users/me", headers=H, timeout=30).json().get("data") or {}
out["plan"] = {k: (me.get("plan") or {}).get(k) for k in ("id", "monthlyBasePriceUsd", "monthlyUsageCreditsUsd", "maxMonthlyUsageUsd")}
acts = []
for q in ("tweet scraper", "twitter search", "twitter user tweets", "twitter followings"):
    items = (requests.get(B + "store", params={"search": q, "limit": 12}, headers=H, timeout=30).json().get("data") or {}).get("items") or []
    acts += [{"q": q, "id": f"{i.get('username')}/{i.get('name')}", "stats": {k: (i.get("stats") or {}).get(k) for k in ("totalUsers7Days", "totalUsers30Days", "lastRunStartedAt")},
              "rating": i.get("actorReviewRating"), "pricing": i.get("currentPricingInfo")} for i in items]
out["actors"] = acts
json.dump(out, open(sys.argv[1], "w"))
