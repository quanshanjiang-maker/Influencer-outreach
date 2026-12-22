"""One-off: raise the approved Apify monthly limit and read actor input schemas. Starts no actor run."""
import json
import os
import sys

import requests

H = {"Authorization": "Bearer " + os.environ["APIFY_TOKEN"]}
B = "https://api.apify.com/v2/"
req = json.load(open(sys.argv[1]))
out = {}
if req.get("set_limit_usd"):
    r = requests.put(B + "users/me/limits", headers=H, json={"maxMonthlyUsageUsd": req["set_limit_usd"]}, timeout=30)
    out["put"] = [r.status_code, r.text[:500]]
out["limits"] = requests.get(B + "users/me/limits", headers=H, timeout=30).json().get("data")
for a in req.get("schemas", []):
    d = requests.get(B + "acts/" + a.replace("/", "~"), headers=H, timeout=30).json().get("data") or {}
    bid = ((d.get("taggedBuilds") or {}).get("latest") or {}).get("buildId")
    b = requests.get(B + "actor-builds/" + str(bid), headers=H, timeout=30).json().get("data") or {}
    s = b.get("inputSchema")
    out[a] = {"schema": json.loads(s) if isinstance(s, str) else s, "readme": (b.get("readme") or "")[:9000]}
json.dump(out, open(sys.argv[2], "w"))
