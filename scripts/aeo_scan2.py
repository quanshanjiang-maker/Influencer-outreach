"""One-off: second batch of AEO/GEO creators on X (TwitterAPI.io), with recent-post stats
and public contact emails. Input/output files are encrypted by the workflow (public repo).

Usage: python scripts/aeo_scan2.py request.json out.json
request.json: {"exclude": [handles already in the table]}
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
SINCE = "2026-10-01"
S = requests.Session()
S.headers["X-API-Key"] = os.environ["TWITTERAPI_IO_KEY"]
CALLS = 0
MAX_PROFILE_CALLS = 260
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,10}")
BAD_EMAIL = re.compile(r"(\.png|\.jpg|\.webp|\.gif|\.svg|example\.|sentry|wixpress|domain\.com|email\.com|yourname|"
                       r"@2x|u003e|godaddy|cloudflare|placeholder)", re.I)

COMPETITORS = {
    "Profound": ['"tryprofound"', '"Profound AI"', "@tryprofound"],
    "Peec AI": ['"Peec AI"', '"peec.ai"', "@peec_ai"],
    "AthenaHQ": ['"AthenaHQ"', '"Athena HQ"'],
    "Otterly.AI": ['"Otterly.AI"', '"OtterlyAI"', '"otterly ai"'],
    "Scrunch AI": ['"Scrunch AI"', '"scrunchai"'],
    "Goodie AI": ['"Goodie AI"', '"higoodie"'],
    "AirOps": ['"AirOps"', "@airopshq"],
    "Semrush AI": ['"Semrush AI Toolkit"', '"Semrush AIO"', '"Semrush Enterprise AIO"', '"Semrush AI visibility"'],
    "Ahrefs Brand Radar": ['"Brand Radar"'],
    "Writesonic": ['"Writesonic"'],
    "HubSpot AEO": ['"AEO Grader"', '"HubSpot AEO"'],
    "Evertune": ['"Evertune"'],
    "Bluefish": ['"Bluefish AI"', '"bluefishai"'],
    "Rankscale": ['"Rankscale"'],
    "Promptwatch": ['"Promptwatch"'],
}
KEYWORDS = [
    '"answer engine optimization"', '"generative engine optimization"', '("AEO" ("ChatGPT" OR "AI search" OR SEO))',
    '("GEO" ("AI search" OR ChatGPT OR Perplexity) SEO)', '"AI search visibility"', '"rank in ChatGPT"',
    '"ChatGPT shopping"', '"agentic commerce"', '(Shopify ("ChatGPT" OR "AI search" OR "AI Overviews"))',
    '("ecommerce" ("AI search" OR "ChatGPT search" OR "AI Overviews"))',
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
            "website": site, "created": a.get("createdAt", ""), "blue": a.get("isBlueVerified"),
            "dm_open": a.get("canDm"), "emails": sorted(set(EMAIL.findall(bio)))}


people = {}


def add(t, source, kind):
    u = user_rec(t.get("author"))
    h = u["handle"]
    if not h or h.lower() in EXCLUDE:
        return
    p = people.setdefault(h.lower(), dict(u, evidence=[]))
    if len(p["evidence"]) < 4:
        p["evidence"].append({"source": source, "kind": kind, "link": t.get("url"), "text": (t.get("text") or "")[:300],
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
        rows.append((v, eng, bool(t.get("quoted_tweet"))))
    if not rows:
        return {"posts": 0}
    views = [r[0] for r in rows]
    quotes = [r[0] for r in rows if r[2]]
    return {"posts": len(rows), "median": statistics.median(views), "avg": sum(views) / len(views),
            "eng_rate": sum(r[1] for r in rows) / max(sum(views), 1), "last_qrt": quotes[0] if quotes else None,
            "days_since_post": (datetime.now(timezone.utc) - last).days if last else None}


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


def main(src, dst):
    global EXCLUDE
    req = json.load(open(src))
    global SINCE
    SINCE = req.get("since", SINCE)
    EXCLUDE = {h.lower() for h in req["exclude"]}
    global MAX_PROFILE_CALLS
    MAX_PROFILE_CALLS = req.get("max_profiles", MAX_PROFILE_CALLS)
    comps = {} if req.get("skip_competitors") else req.get("competitors", COMPETITORS)
    keywords = req.get("keywords", KEYWORDS)
    comp_pages = req.get("comp_pages", 2)
    comp_min = req.get("comp_min_faves", 3)
    top_faves = req.get("top_faves", 20)
    for comp, terms in comps.items():
        q = "(" + " OR ".join(terms) + f") lang:en since:{SINCE} -filter:replies"
        for t in search(q + f" min_faves:{comp_min}", comp_pages):
            add(t, comp, "competitor")
        for t in search(q + " min_faves:10", comp_pages, "Top"):
            add(t, comp, "competitor")
    for kw in keywords:
        q = f"{kw} lang:en since:{SINCE} -filter:replies"
        for t in search(q + " min_faves:3", req.get("latest_pages", 2)):
            add(t, kw, "keyword")
        for t in search(q + f" min_faves:{top_faves}", 2, "Top"):
            add(t, kw, "keyword")
    searched = CALLS

    # Pre-filter, keep every big account, then rank the rest by follower count
    pool = []
    for p in people.values():
        f = p["followers"]
        if f < 1000:
            continue
        if f < 20000 and p["following"] / max(f, 1) > 0.8:
            continue
        if req.get("max_followers") and f > req["max_followers"]:
            continue
        if req.get("loc_regex") and not re.search(req["loc_regex"], p["location"] or "", re.I):
            continue
        if req.get("bio_regex") and not re.search(req["bio_regex"], p["bio"] or "", re.I):
            continue
        pool.append(p)
    big = [p for p in pool if p["followers"] >= 50000]
    rest = sorted([p for p in pool if p["followers"] < 50000], key=lambda p: -len(p["evidence"]) * 1e6 - p["followers"])
    picked = (big + rest)[:MAX_PROFILE_CALLS]
    for p in picked:
        p["stats"] = stats(p["handle"])

    passed = [p for p in picked if p["stats"].get("posts") and p["stats"]["median"] >= 300
              and p["stats"].get("days_since_post") is not None and p["stats"]["days_since_post"] <= 14]
    todo = [p for p in passed if p["website"]]
    with cf.ThreadPoolExecutor(12) as ex:
        for p, em in zip(todo, ex.map(lambda p: site_emails(p["website"]), todo)):
            p["site_emails"] = em
    out = {"calls": CALLS, "search_calls": searched, "people_found": len(people), "pool": len(pool),
           "checked": len(picked), "passed": passed,
           "failed": [{k: p[k] for k in ("handle", "followers", "stats")} for p in picked if p not in passed]}  # noqa
    if req.get("dump_people"):
        out["people"] = {p["handle"]: p["evidence"] for p in people.values()}
    json.dump(out, open(dst, "w"), ensure_ascii=False)
    print(f"done: {len(people)} found, {len(picked)} checked, {len(passed)} passed, {CALLS} calls", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
