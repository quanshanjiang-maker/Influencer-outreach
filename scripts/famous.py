"""One-off, read-only: look up a fixed list of well-known paid-ads creators on X.
For each handle: profile, last 10 own normal posts (median views, ER), bio link,
and locations of repliers under their most-replied recent post. Sends nothing."""
import json, os, re, statistics, sys, time
from datetime import datetime, timezone
import requests

BASE = "https://api.twitterapi.io"
S = requests.Session()
S.headers["X-API-Key"] = os.environ.get("TWITTERAPI_IO_KEY", "")


def get(path, params):
    for attempt in range(5):
        try:
            r = S.get(BASE + path, params=params, timeout=30)
        except requests.RequestException:
            time.sleep(2 ** attempt); continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2 ** attempt); continue
        if r.status_code >= 400:
            return {"_err": r.status_code, "_txt": r.text[:200]}
        return r.json()
    return {}


def parse_dt(s):
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc) if "z" not in fmt else datetime.strptime(s, fmt)
        except (ValueError, TypeError):
            pass
    return None


def tweets_of(d):
    return d.get("tweets") or (d.get("data") or {}).get("tweets") or []


def normal(t, u):
    if t.get("retweeted_tweet") or t.get("isReply") or t.get("inReplyToId"):
        return False
    if ((t.get("author") or {}).get("userName") or u).lower() != u.lower():
        return False
    return not re.search(r"#ad\b|paid partnership|#sponsored", t.get("text") or "", re.I)


def one(u, now):
    info = get("/twitter/user/info", {"userName": u})
    a = info.get("data") or {}
    if not a or not a.get("userName"):
        return {"h": u, "exists": False, "err": info.get("_err"), "txt": info.get("_txt") or info.get("msg")}
    u = a["userName"]
    pb = ((a.get("profile_bio") or {}).get("entities") or {})
    urls = [x.get("expanded_url") for x in ((pb.get("url") or {}).get("urls") or [])]
    urls += [x.get("expanded_url") for x in ((pb.get("description") or {}).get("urls") or [])]
    row = {"h": u, "exists": True, "name": a.get("name"), "fol": a.get("followers"), "loc": a.get("location"),
           "bio": a.get("description"), "urls": [x for x in urls if x], "blue": a.get("isBlueVerified")}
    ts = []
    cursor = ""
    for _ in range(2):
        p = {"userName": u, "includeReplies": "false"}
        if cursor:
            p["cursor"] = cursor
        d = get("/twitter/user/last_tweets", p)
        ts += [t for t in tweets_of(d) if normal(t, u)]
        if len(ts) >= 10 or not d.get("has_next_page"):
            break
        cursor = d.get("next_cursor") or ""
        if not cursor:
            break
    ts.sort(key=lambda t: parse_dt(t.get("createdAt") or "") or now, reverse=True)
    t10 = ts[:10]
    if not t10:
        return row
    v = [int(t.get("viewCount") or 0) for t in t10]
    eng = sum(int(t.get(k) or 0) for t in t10 for k in ("likeCount", "retweetCount", "replyCount", "quoteCount"))
    last = parse_dt(t10[0].get("createdAt") or "")
    row.update({"n": len(t10), "views": v, "med10": statistics.median(v), "er": round(100 * eng / sum(v), 2) if sum(v) else 0,
                "days": (now - last).days if last else None, "topics": [(t.get("text") or "")[:120] for t in t10[:4]]})
    top = max(t10, key=lambda t: int(t.get("replyCount") or 0))
    rd = get("/twitter/tweet/replies", {"tweetId": top.get("id")})
    row["repl_loc"] = [((r.get("author") or {}).get("location") or "") for r in tweets_of(rd)[:20]
                       if ((r.get("author") or {}).get("userName") or "").lower() != u.lower()]
    return row


def main(req, out):
    hs = json.load(open(req))["handles"]
    now = datetime.now(timezone.utc)
    res = []
    for h in hs:
        try:
            res.append(one(h, now))
        except Exception as e:  # noqa: BLE001
            res.append({"h": h, "error": str(e)[:200]})
        print(h, res[-1].get("exists"), res[-1].get("med10"))
    json.dump(res, open(out, "w"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
