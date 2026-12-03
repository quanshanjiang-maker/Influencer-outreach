"""One-off: e-commerce creators on X (TwitterAPI.io) with recent-post stats, topic share,
reply-section samples and public contact emails. Output is encrypted by the workflow (public repo).

Usage: python scripts/ecom_scan.py out.json
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import statistics
import sys
import time
import urllib.parse
from datetime import datetime, timezone

import requests

BASE = "https://api.twitterapi.io"
SINCE = "2026-11-03"
S = requests.Session()
S.headers["X-API-Key"] = os.environ["TWITTERAPI_IO_KEY"]
CALLS = 0
MAX_PROFILES = 330
MAX_REPLY_CHECKS = 150
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,10}")
BAD_EMAIL = re.compile(r"(\.png|\.jpg|\.webp|\.gif|\.svg|example\.|sentry|wixpress|domain\.com|email\.com|yourname|"
                       r"@2x|u003e|godaddy|cloudflare|placeholder|shopify\.com$|klaviyo\.com$)", re.I)
ECOM = re.compile(r"\b(shopify|e-?com(merce)?|dtc|d2c|amazon|fba|tiktok shop|roas|aov|ltv|cac|cpa|klaviyo|"
                  r"email (marketing|flows?)|sms|conversion rate|cro|checkout|bfcm|black friday|cyber monday|"
                  r"meta ads|facebook ads|ad creative|ugc|retention|subscriptions?|wholesale|inventory|"
                  r"sku|product page|landing page|store|brand|cpg|retail|merch|shoppers?|ecom)\b", re.I)
ECOM_BIO = re.compile(r"(shopify|e-?com|dtc|d2c|amazon|fba|tiktok shop|brand|store|cpg|retail|klaviyo|cro|"
                      r"conversion|media buy|meta ads|ads|growth|founder|ceo|operator|agency|email|sms|retention)", re.I)

KEYWORDS = [
    '(BFCM (Shopify OR DTC OR brand OR revenue OR store))',
    '("Shopify store" OR "Shopify brand" OR "Shopify Plus")',
    '(DTC (brand OR brands OR founder OR CAC OR AOV))',
    '(ecom (ROAS OR CPA OR AOV OR creatives OR "Meta ads"))',
    '(ecommerce (founder OR "conversion rate" OR AOV OR LTV OR retention))',
    '("Amazon FBA" OR "Amazon seller" OR "Amazon sellers")',
    '("TikTok Shop" (sellers OR brand OR GMV OR affiliates))',
    '(Klaviyo (flows OR revenue OR "email marketing" OR SMS))',
    '(CRO (Shopify OR ecommerce OR "product page" OR checkout))',
    '("ChatGPT shopping" OR "agentic commerce" OR "AI shopping")',
    '(("AI search" OR ChatGPT OR Perplexity) (Shopify OR ecommerce OR "product pages"))',
    '("8-figure brand" OR "7-figure brand" OR "9-figure brand")',
    '("Meta ads" (Shopify OR ecom OR DTC) creative)',
]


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


def user_rec(a):
    a = a or {}
    bio = a.get("description", "") or ""
    urls = (((a.get("profile_bio") or {}).get("entities") or {}).get("url") or {}).get("urls") or []
    site = urls[0].get("expanded_url", "") if urls else ""
    return {"handle": a.get("userName", ""), "name": a.get("name", ""), "followers": n(a.get("followers")),
            "following": n(a.get("following")), "bio": bio, "location": a.get("location", "") or "",
            "website": site, "blue": a.get("isBlueVerified"), "dm_open": a.get("canDm"),
            "emails": sorted(set(EMAIL.findall(bio)))}


people = {}


def add(t, source):
    u = user_rec(t.get("author"))
    h = u["handle"]
    if not h:
        return
    p = people.setdefault(h.lower(), dict(u, evidence=[]))
    if len(p["evidence"]) < 3:
        p["evidence"].append({"source": source, "link": t.get("url"), "text": (t.get("text") or "")[:200],
                              "likes": n(t.get("likeCount")), "views": n(t.get("viewCount"))})


def search(q, pages, qtype="Latest"):
    cursor = ""
    for _ in range(pages):
        params = {"query": q, "queryType": qtype}
        if cursor:
            params["cursor"] = cursor
        d = get("/twitter/tweet/advanced_search", params)
        for t in d.get("tweets") or []:
            if not t.get("retweeted_tweet"):
                yield t
        if not d.get("has_next_page") or not d.get("next_cursor"):
            break
        cursor = d["next_cursor"]


def stats(handle):
    d = get("/twitter/user/last_tweets", {"userName": handle})
    d = d.get("data") if isinstance(d.get("data"), dict) else d
    rows, last = [], None
    for t in d.get("tweets") or []:
        try:
            at = datetime.strptime(t.get("createdAt", ""), "%a %b %d %H:%M:%S %z %Y")
            last = max(last, at) if last else at
        except ValueError:
            pass
        if t.get("retweeted_tweet") or t.get("isReply"):
            continue
        v = n(t.get("viewCount"))
        if not v:
            continue
        eng = n(t.get("likeCount")) + n(t.get("retweetCount")) + n(t.get("replyCount")) + n(t.get("quoteCount"))
        rows.append({"id": t.get("id"), "url": t.get("url"), "views": v, "eng": eng,
                     "replies": n(t.get("replyCount")), "text": (t.get("text") or "")[:220],
                     "ecom": bool(ECOM.search(t.get("text") or ""))})
    if not rows:
        return {"posts": 0}
    views = [r["views"] for r in rows]
    return {"posts": len(rows), "median": statistics.median(views), "avg": sum(views) / len(views),
            "eng_rate": sum(r["eng"] for r in rows) / max(sum(views), 1),
            "ecom_share": sum(r["ecom"] for r in rows) / len(rows),
            "days_since_post": (datetime.now(timezone.utc) - last).days if last else None,
            "sample": [r["text"][:140] for r in rows[:8]], "_rows": rows}


def replies(tweet_id, owner):
    out = []
    d = get("/twitter/tweet/replies", {"tweetId": tweet_id})
    tweets = d.get("tweets") or d.get("replies") or []
    if not tweets:
        d = get("/twitter/tweet/advanced_search", {"query": f"conversation_id:{tweet_id}", "queryType": "Latest"})
        tweets = d.get("tweets") or []
    for t in tweets:
        a = t.get("author") or {}
        if (a.get("userName") or "").lower() == owner.lower():
            continue
        out.append({"h": a.get("userName"), "f": n(a.get("followers")), "bio": (a.get("description") or "")[:140],
                    "text": (t.get("text") or "")[:160], "likes": n(t.get("likeCount"))})
    return out[:30]


def site_emails(url):
    hdr = {"User-Agent": "Mozilla/5.0 (compatible; research-bot)"}

    def fetch(u):
        try:
            r = requests.get(u, headers=hdr, timeout=12, allow_redirects=True)
            return r.url, r.text[:800000]
        except Exception:
            return u, ""
    base, html = fetch(url)
    pages = [(base, html)]
    links = set(re.findall(r'href=["\']([^"\']+)', html))
    for link in [x for x in links if re.search(r"(contact|about|work-with|sponsor|advertis|hire|partner)", x, re.I)][:4]:
        pages.append(fetch(urllib.parse.urljoin(base, link)))
    found = set()
    for _, t in pages:
        t = t.replace("&#64;", "@").replace("[at]", "@").replace("(at)", "@")
        for m in EMAIL.findall(t):
            m = m.strip(".").lower()
            if not BAD_EMAIL.search(m):
                found.add(m)
    return sorted(found)


def main(dst):
    for kw in KEYWORDS:
        q = f"{kw} lang:en since:{SINCE} -filter:replies"
        for t in search(q + " min_faves:15", 3):
            add(t, kw)
        for t in search(q + " min_faves:40", 2, "Top"):
            add(t, kw)
    searched = CALLS

    pool = []
    for p in people.values():
        f = p["followers"]
        if f < 1000:
            continue
        if f < 20000 and p["following"] / max(f, 1) > 0.8:
            continue
        if not ECOM_BIO.search(p["bio"] or "") and len(p["evidence"]) < 2:
            continue
        pool.append(p)
    pool.sort(key=lambda p: -len(p["evidence"]) * 1e7 - min(p["followers"], 300000))
    picked = pool[:MAX_PROFILES]
    with cf.ThreadPoolExecutor(6) as ex:
        for p, s in zip(picked, ex.map(lambda p: stats(p["handle"]), picked)):
            p["stats"] = s

    def ok(p):
        s = p["stats"]
        return (s.get("posts", 0) >= 3 and s["median"] >= 300 and s.get("days_since_post") is not None
                and s["days_since_post"] <= 14 and s["ecom_share"] >= 0.4)
    passed = [p for p in picked if ok(p)]
    passed.sort(key=lambda p: -p["stats"]["ecom_share"])
    for p in passed[:MAX_REPLY_CHECKS]:
        rows = sorted([r for r in p["stats"]["_rows"] if r["replies"] >= 4], key=lambda r: -r["replies"])[:2]
        p["reply_check"] = [{"post": r["url"], "post_text": r["text"][:120], "replies": replies(r["id"], p["handle"])}
                            for r in rows]
    for p in picked:
        p["stats"].pop("_rows", None)
    todo = [p for p in passed if p["website"]]
    with cf.ThreadPoolExecutor(12) as ex:
        for p, em in zip(todo, ex.map(lambda p: site_emails(p["website"]), todo)):
            p["site_emails"] = em
    out = {"calls": CALLS, "search_calls": searched, "people_found": len(people), "pool": len(pool),
           "checked": len(picked), "passed": passed,
           "failed": [{"handle": p["handle"], "followers": p["followers"],
                       "stats": {k: v for k, v in p["stats"].items() if k != "sample"}} for p in picked if p not in passed]}
    json.dump(out, open(dst, "w"), ensure_ascii=False)
    print(f"done: {len(people)} found, {len(picked)} checked, {len(passed)} passed, {CALLS} calls", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1])
