"""One-off: metrics for the Black Friday quote posts (TwitterAPI.io).

Usage: python scripts/bf_perf.py data/bf/tweet_ids.txt out.json
The first id is the brand's launch post; its quote tweets are also collected so
posts missing from the list (and unpaid ones) show up. Output goes to a file only.
"""
from __future__ import annotations

import json
import os
import sys
import time

import requests

BASE = "https://api.twitterapi.io"
S = requests.Session()
S.headers["X-API-Key"] = os.environ["TWITTERAPI_IO_KEY"]
CALLS = 0
KEYS = ("id", "url", "text", "createdAt", "viewCount", "likeCount", "retweetCount", "replyCount",
        "quoteCount", "bookmarkCount", "lang", "isReply", "conversationId", "inReplyToId")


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
            return {"_error": r.status_code, "_body": r.text[:300]}
        try:
            return r.json()
        except ValueError:
            return {}
    return {}


def slim(t: dict) -> dict:
    a = t.get("author") or {}
    out = {k: t.get(k) for k in KEYS}
    out["author"] = {k: a.get(k) for k in ("userName", "name", "followers", "location", "isBlueVerified")}
    out["quoted_id"] = (t.get("quoted_tweet") or {}).get("id")
    return out


def paged(path, params, key="tweets", pages=10):
    res, cursor = [], ""
    for _ in range(pages):
        p = dict(params)
        if cursor:
            p["cursor"] = cursor
        d = get(path, p)
        batch = d.get(key) or []
        res += batch
        if not batch or not d.get("has_next_page") or not d.get("next_cursor"):
            break
        cursor = d["next_cursor"]
    return res


def main():
    ids = [x.strip() for x in open(sys.argv[1]) if x.strip()]
    launch = ids[0]
    raw = get("/twitter/tweets", {"tweet_ids": ",".join(ids)})
    posts = [slim(t) for t in (raw.get("tweets") or [])]
    quotes = [slim(t) for t in paged("/twitter/tweet/quotes", {"tweetId": launch, "includeReplies": "true"})]
    rts = paged("/twitter/tweet/retweeters", {"tweetId": launch}, key="users", pages=5)
    retweeters = [{k: u.get(k) for k in ("userName", "followers")} for u in rts]
    replies = {}
    for p in posts:
        if p["id"] == launch:
            continue
        rs = paged("/twitter/tweet/replies", {"tweetId": p["id"]}, pages=2)
        replies[p["id"]] = [{"user": (r.get("author") or {}).get("userName"),
                             "followers": (r.get("author") or {}).get("followers"),
                             "text": (r.get("text") or "")[:200], "views": r.get("viewCount"),
                             "likes": r.get("likeCount")} for r in rs]
    out = {"posts": posts, "quotes": quotes, "retweeters": retweeters, "replies": replies, "calls": CALLS,
           "missing": [i for i in ids if i not in {p["id"] for p in posts}], "raw_error": raw.get("_error"),
           "raw_body": raw.get("_body")}
    json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
    print("posts", len(posts), "quotes", len(quotes), "retweeters", len(retweeters), "calls", CALLS)


if __name__ == "__main__":
    main()
