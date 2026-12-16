"""One-off, read-only: accounts followed by many well-known paid-ads/ecom creators (community recognition proxy).
Counts followings across seeds, keeps >=10k followers, measures the top N with famous.one(). Sends nothing."""
import collections, json, sys, os
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(__file__))
import famous

req = json.load(open(sys.argv[1]))
seeds, skip = req["seeds"], {h.lower() for h in req["skip"]}
cnt, info = collections.Counter(), {}
for s in seeds:
    cursor = ""
    for _ in range(3):
        p = {"userName": s, "pageSize": 200}
        if cursor:
            p["cursor"] = cursor
        d = famous.get("/twitter/user/followings", p)
        for x in d.get("followings") or d.get("users") or []:
            u = x.get("userName")
            if u:
                cnt[u] += 1
                info[u] = {"fol": x.get("followers") or x.get("followers_count") or 0, "name": x.get("name"), "bio": (x.get("description") or "")[:140]}
        if not d.get("has_next_page") or not d.get("next_cursor"):
            break
        cursor = d["next_cursor"]
cands = [u for u, c in cnt.most_common() if c >= 3 and u.lower() not in skip and info[u]["fol"] >= 8000]
top = [{"h": u, "c": cnt[u], **info[u]} for u in cands[:80]]
now = datetime.now(timezone.utc)
meas = []
for t in top[: int(req.get("measure", 30))]:
    r = famous.one(t["h"], now); r["c"] = t["c"]; meas.append(r)
json.dump({"top": top, "measured": meas}, open(sys.argv[2], "w"))
print(len(cnt), len(top), len(meas))
print("sample", json.dumps(d)[:300] if "d" in dir() else "")
