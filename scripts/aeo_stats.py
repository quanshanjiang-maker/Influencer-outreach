"""One-off: recent-post stats for a list of X handles (TwitterAPI.io).

Usage: python scripts/aeo_stats.py handles.json stats.json
Output is written to a file only (the repo is public; the workflow encrypts it).
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time

import requests

BASE = "https://api.twitterapi.io"
S = requests.Session()
S.headers["X-API-Key"] = os.environ["TWITTERAPI_IO_KEY"]
CALLS = 0
PROMO = re.compile(r"#ad\b|#sponsored|\bsponsored\b|\bpartnered with\b|\bin partnership\b|\bpaid partnership\b|"
                   r"profound|peec|athenahq|otterly|scrunch|goodie|airops|\bgauge\b", re.I)


def get(path, params):
    global CALLS
    for attempt in range(4):
        CALLS += 1
        try:
            r = S.get(BASE + path, params=params, timeout=30)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2 ** attempt + 1)
            continue
        if r.status_code >= 400:
            return {}
        try:
            return r.json()
        except ValueError:
            return {}
    return {}


def n(x):
    try:
        return int(x or 0)
    except (TypeError, ValueError):
        return 0


def stats(handle: str) -> dict:
    tweets, cursor, author = [], "", {}
    for _ in range(3):  # about 60 recent tweets
        p = {"userName": handle}
        if cursor:
            p["cursor"] = cursor
        d = get("/twitter/user/last_tweets", p)
        d = d.get("data") if isinstance(d.get("data"), dict) else d
        batch = d.get("tweets") or []
        tweets += batch
        if not batch or not d.get("has_next_page") or not d.get("next_cursor"):
            break
        cursor = d["next_cursor"]
    rows = []
    for t in tweets:
        if t.get("retweeted_tweet") or t.get("isReply"):
            continue
        author = author or (t.get("author") or {})
        v = n(t.get("viewCount"))
        eng = n(t.get("likeCount")) + n(t.get("retweetCount")) + n(t.get("replyCount")) + n(t.get("quoteCount"))
        text = (t.get("text") or "") + " " + json.dumps((t.get("quoted_tweet") or {}).get("author", {}).get("userName", ""))
        rows.append({"views": v, "eng": eng, "promo": bool(PROMO.search(text)), "quote": bool(t.get("quoted_tweet")),
                     "at": t.get("createdAt", ""), "url": t.get("url", "")})
    normal = [r["views"] for r in rows if not r["promo"] and r["views"]]
    promo = [r["views"] for r in rows if r["promo"] and r["views"]]
    quotes = [r for r in rows if r["quote"] and r["views"]]
    allv = [r["views"] for r in rows if r["views"]]
    tot_v = sum(allv)
    tot_e = sum(r["eng"] for r in rows if r["views"])
    return {
        "handle": handle, "posts": len(rows), "first": rows[-1]["at"] if rows else "", "last": rows[0]["at"] if rows else "",
        "median_normal": statistics.median(normal) if normal else None,
        "avg": (tot_v / len(allv)) if allv else None,
        "median_promo": statistics.median(promo) if promo else None, "n_promo": len(promo),
        "last_qrt": quotes[0]["views"] if quotes else None, "last_qrt_url": quotes[0]["url"] if quotes else "",
        "eng_rate": (tot_e / tot_v) if tot_v else None,
        "followers": n(author.get("followers")), "following": n(author.get("following")),
        "blue": bool(author.get("isBlueVerified")),
    }


def main(src, dst):
    handles = json.load(open(src))
    out = []
    for h in handles:
        try:
            out.append(stats(h))
        except Exception as e:  # keep going
            out.append({"handle": h, "error": str(e)[:200]})
    json.dump({"calls": CALLS, "rows": out}, open(dst, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
