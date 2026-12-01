"""One-off scan: creators who worked with or amplified AEO/GEO competitors on X.

Writes results.json (not printed: the repo is public). Uses TWITTERAPI_IO_KEY.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

import requests

BASE = "https://api.twitterapi.io"
SINCE = "2026-06-01"
S = requests.Session()
S.headers["X-API-Key"] = os.environ["TWITTERAPI_IO_KEY"]
CALLS = 0

COMPETITORS = {
    "Profound": {"handles": ["tryprofound", "profound"], "terms": ['"tryprofound"', '"Profound AI"']},
    "Peec AI": {"handles": ["peec_ai", "peecai"], "terms": ['"Peec AI"', '"peec.ai"']},
    "AthenaHQ": {"handles": ["athenahq_ai", "athena_hq", "athenahq"], "terms": ['"AthenaHQ"', '"Athena HQ"']},
    "Otterly.AI": {"handles": ["otterlyai", "otterly_ai"], "terms": ['"Otterly.AI"', '"OtterlyAI"', '"otterly ai"']},
    "Scrunch AI": {"handles": ["scrunchai", "scrunch_ai"], "terms": ['"Scrunch AI"', '"scrunchai"']},
    "Goodie AI": {"handles": ["goodie_ai", "higoodie", "goodieai"], "terms": ['"Goodie AI"', '"higoodie"']},
    "AirOps": {"handles": ["airopshq", "airops"], "terms": ['"AirOps"']},
    "Gauge": {"handles": ["withgauge", "gaugeai"], "terms": ['"withgauge"', '"Gauge AI"']},
}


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


def user_rec(a):
    a = a or {}
    bio = a.get("description", "") or ""
    urls = (((a.get("profile_bio") or {}).get("entities") or {}).get("url") or {}).get("urls") or []
    site = urls[0].get("expanded_url", "") if urls else ""
    emails = sorted(set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", bio)))
    return {
        "handle": a.get("userName", ""), "name": a.get("name", ""), "followers": a.get("followers") or 0,
        "following": a.get("following") or 0, "bio": bio, "location": a.get("location", "") or "",
        "website": site, "created": a.get("createdAt", ""), "blue": a.get("isBlueVerified"),
        "dm_open": a.get("canDm"), "emails": emails, "tweets_count": a.get("statusesCount"),
    }


people = {}


def add(user, competitor, rel, link, text="", likes=0, views=0):
    u = user_rec(user)
    h = u["handle"]
    if not h:
        return
    p = people.setdefault(h.lower(), dict(u, evidence=[]))
    if u["followers"] and not p["followers"]:
        p.update(u, evidence=p["evidence"])
    p["evidence"].append({"competitor": competitor, "rel": rel, "link": link, "text": (text or "")[:400],
                          "likes": likes, "views": views})


def search(q, pages):
    cursor = ""
    for _ in range(pages):
        params = {"query": q, "queryType": "Latest"}
        if cursor:
            params["cursor"] = cursor
        d = get("/twitter/tweet/advanced_search", params)
        for t in d.get("tweets") or []:
            yield t
        if not d.get("has_next_page") or not d.get("next_cursor"):
            break
        cursor = d["next_cursor"]


report = {"competitors": {}, "launch_posts": []}
for comp, cfg in COMPETITORS.items():
    handles = []
    for h in cfg["handles"]:
        info = get("/twitter/user/info", {"userName": h}).get("data") or {}
        if info.get("userName") and (info.get("followers") or 0) >= 300:
            handles.append(info["userName"])
            report["competitors"].setdefault(comp, []).append(user_rec(info))
    exclude = " ".join(f"-from:{h}" for h in handles)
    terms = list(cfg["terms"]) + [f"@{h}" for h in handles]
    q_terms = "(" + " OR ".join(terms) + ")"

    # 1) Launch / top posts from the competitor's own account(s)
    posts = []
    for h in handles:
        for t in search(f"from:{h} since:{SINCE} -filter:replies", 4):
            if t.get("retweeted_tweet"):
                continue
            posts.append(t)
    posts.sort(key=lambda t: (t.get("retweetCount") or 0) * 3 + (t.get("quoteCount") or 0) * 3 + (t.get("likeCount") or 0), reverse=True)
    for t in posts[:6]:
        tid = t.get("id")
        report["launch_posts"].append({"competitor": comp, "url": t.get("url"), "text": (t.get("text") or "")[:300],
                                       "created": t.get("createdAt"), "likes": t.get("likeCount"),
                                       "rts": t.get("retweetCount"), "quotes": t.get("quoteCount")})
        cursor = ""
        for _ in range(3):
            params = {"tweetId": tid}
            if cursor:
                params["cursor"] = cursor
            d = get("/twitter/tweet/retweeters", params)
            for u in d.get("users") or []:
                add(u, comp, "repost", t.get("url"))
            if not d.get("has_next_page") or not d.get("next_cursor"):
                break
            cursor = d["next_cursor"]
        cursor = ""
        for _ in range(2):
            params = {"tweetId": tid}
            if cursor:
                params["cursor"] = cursor
            d = get("/twitter/tweet/quotes", params)
            for q in d.get("tweets") or []:
                add(q.get("author"), comp, "quote", q.get("url"), q.get("text"), q.get("likeCount") or 0, q.get("viewCount") or 0)
            if not d.get("has_next_page") or not d.get("next_cursor"):
                break
            cursor = d["next_cursor"]

    # 2) Sponsored / partnership posts
    spon = '(#ad OR #sponsored OR sponsored OR "partnered with" OR "partnering with" OR "in partnership" OR affiliate OR "use code" OR "promo code" OR "thanks to")'
    for t in search(f"{q_terms} {spon} {exclude} lang:en since:{SINCE}", 4):
        if t.get("retweeted_tweet"):
            continue
        add(t.get("author"), comp, "sponsored?", t.get("url"), t.get("text"), t.get("likeCount") or 0, t.get("viewCount") or 0)

    # 3) Organic mentions / reviews with some traction
    for t in search(f"{q_terms} {exclude} lang:en min_faves:3 since:{SINCE} -filter:replies", 5):
        if t.get("retweeted_tweet"):
            continue
        add(t.get("author"), comp, "mention", t.get("url"), t.get("text"), t.get("likeCount") or 0, t.get("viewCount") or 0)

report["people"] = list(people.values())
report["api_calls"] = CALLS
with open("results.json", "w") as f:
    json.dump(report, f, ensure_ascii=False)
print(f"done: {len(people)} people, {len(report['launch_posts'])} launch posts, {CALLS} calls", file=sys.stderr)
