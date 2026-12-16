"""One-off, read-only: find new X creators for ChatGPT Ads batch 4 (email-findable) with TwitterAPI.io.

Steps: search recent posts per query -> authors -> skip handles already in the
Creator Bank (sha256 prefix list) -> bio/follower prefilter -> last tweets ->
10-post median / average views and engagement rate -> for passers, the
replies under their best recent post with each replier's profile location.
Writes JSON to the output path. Sends nothing, changes nothing.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone

import requests

BASE = "https://api.twitterapi.io"
S = requests.Session()
S.headers["X-API-Key"] = os.environ.get("TWITTERAPI_IO_KEY", "")
CALLS = {"n": 0}
ERRS = []

KW = re.compile(r"\b(ads?|media ?buy|paid (social|media|ads)|meta|facebook|tiktok|google ads|ppc|roas|performance|growth|marketing|marketer|dtc|d2c|ecom|e-com|shopify|brand|creative|ugc|copywrit|cro|funnel|acquisition|cmo|affiliate|ad spend|scal|dropship|founder)", re.I)
BAD = re.compile(r"(agency|we help|book a call|whatsapp|telegram|crypto|web3|nft|memecoin|forex|trading signals|\$[A-Z]{2,}\b|official account|we are|our team)", re.I)


EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
LINKHUB = re.compile(r"(linktr\.ee|skool\.com|whop\.com|t\.me|telegram|wa\.me|whatsapp|beacons\.ai|stan\.store|bio\.link|lnk\.bio|calendly|x\.com|twitter\.com|youtube\.com|instagram\.com|tiktok\.com)", re.I)
NEWS = re.compile(r"(newsletter|substack|beehiiv|convertkit|kit\.com|podcast)", re.I)


def get(path, params):
    for attempt in range(5):
        try:
            r = S.get(BASE + path, params=params, timeout=30)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        CALLS["n"] += 1
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2 ** attempt)
            continue
        if r.status_code >= 400:
            ERRS.append([path, r.status_code, r.text[:200]])
            if len(ERRS) <= 3:
                print("error", path, r.status_code, r.text[:200])
            return {}
        return r.json()
    return {}


def h16(u):
    return hashlib.sha256(u.lower().encode()).hexdigest()[:16]


def parse_dt(s):
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            d = datetime.strptime(s, fmt)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            pass
    return None


def tweets_of(data):
    return data.get("tweets") or (data.get("data") or {}).get("tweets") or []


def is_own_normal(t, user):
    if t.get("retweeted_tweet") or t.get("isReply") or t.get("inReplyToId"):
        return False
    a = (t.get("author") or {}).get("userName", user)
    if a.lower() != user.lower():
        return False
    txt = t.get("text") or ""
    if re.search(r"#ad\b|paid partnership|#sponsored", txt, re.I):
        return False
    return True


def main(req_path, out_path):
    req = json.load(open(req_path))
    bank = set(req["bank_sha16"])
    since = req.get("since", "")
    pages = int(req.get("pages", 3))
    max_users = int(req.get("max_users", 400))
    now = datetime.now(timezone.utc)

    authors, hits = {}, {}
    for q, qt in [(q, qt) for q in req["queries"] for qt in req.get("qtypes", ["Top"])]:
        base = q[4:] if q.startswith("RAW:") else f'"{q}"'
        query = f'{base} lang:en -filter:replies min_faves:5' + (f" since:{since}" if since else "")
        cursor = ""
        for _ in range(pages):
            p = {"query": query, "queryType": qt}
            if cursor:
                p["cursor"] = cursor
            d = get("/twitter/tweet/advanced_search", p)
            for t in d.get("tweets") or []:
                a = t.get("author") or {}
                u = a.get("userName")
                if not u:
                    continue
                authors[u] = a
                hits.setdefault(u, set()).add(q)
            if not d.get("has_next_page") or not d.get("next_cursor"):
                break
            cursor = d["next_cursor"]
    # Bio mode: X people search (matches name, handle and bio).
    for bq in req.get("bio_queries", []):
        cursor = ""
        for _ in range(int(req.get("bio_pages", 3))):
            p = {"query": bq}
            if cursor:
                p["cursor"] = cursor
            d = get("/twitter/user/search", p)
            for x in d.get("users") or (d.get("data") or {}).get("users") or []:
                u = x.get("userName") or x.get("screen_name")
                if not u:
                    continue
                authors.setdefault(u, {
                    "userName": u, "name": x.get("name"),
                    "followers": x.get("followers") or x.get("followers_count") or 0,
                    "description": x.get("description") or "", "location": x.get("location") or "",
                    "canDm": x.get("canDm"), "profile_bio": x.get("profile_bio") or {},
                })
                hits.setdefault(u, set()).add("bio:" + bq)
            if not d.get("has_next_page") or not d.get("next_cursor"):
                break
            cursor = d["next_cursor"]
        print("bio", bq, len(authors))
    # Seed mode: accounts followed by several known-good creators.
    for seed in req.get("seeds", []):
        cursor = ""
        for _ in range(int(req.get("seed_pages", 2))):
            p = {"userName": seed, "pageSize": 200}
            if cursor:
                p["cursor"] = cursor
            d = get("/twitter/user/followings", p)
            for x in d.get("followings") or d.get("users") or []:
                u = x.get("userName") or x.get("screen_name")
                if not u:
                    continue
                authors.setdefault(u, {
                    "userName": u, "name": x.get("name"),
                    "followers": x.get("followers") or x.get("followers_count") or 0,
                    "description": x.get("description") or "", "location": x.get("location") or "",
                    "canDm": x.get("canDm"), "profile_bio": x.get("profile_bio") or {},
                })
                hits.setdefault(u, set()).add("seed:" + seed)
            if not d.get("has_next_page") or not d.get("next_cursor"):
                break
            cursor = d["next_cursor"]
    print("authors", len(authors), "calls", CALLS["n"])

    cands = []
    for u, a in authors.items():
        if h16(u) in bank:
            continue
        fol = int(a.get("followers") or 0)
        bio = a.get("description") or ""
        if fol < 1000 or BAD.search(bio):
            continue
        if req.get("require_kw") and not KW.search(bio):
            continue
        need = int(req.get("min_hits_without_kw", 2))
        if not KW.search(bio) and len(hits[u]) < need:
            continue
        if req.get("seeds") and sum(1 for h in hits[u] if h.startswith("seed:")) < int(req.get("min_seed_hits", 1)) and len(hits[u]) < 2:
            continue
        cands.append((len(hits[u]), fol, u))
    cands.sort(reverse=True)
    cands = cands[:max_users]
    print("candidates", len(cands))

    results = []
    for _, _, u in cands:
        a = authors[u]
        d = get("/twitter/user/last_tweets", {"userName": u, "includeReplies": "false"})
        if not tweets_of(d) and len(ERRS) > 20 and not results:
            break
        ts = [t for t in tweets_of(d) if is_own_normal(t, u)]
        ts.sort(key=lambda t: parse_dt(t.get("createdAt") or "") or now, reverse=True)
        t10 = ts[:10]
        if len(t10) < 5:
            continue
        v5 = [int(t.get("viewCount") or 0) for t in t10[:5]]
        v10 = [int(t.get("viewCount") or 0) for t in t10]
        eng = sum(int(t.get(k) or 0) for t in t10 for k in ("likeCount", "retweetCount", "replyCount", "quoteCount"))
        views = sum(v10)
        er = round(100 * eng / views, 2) if views else 0
        med5 = statistics.median(v5)
        med10 = statistics.median(v10)
        avg10 = round(sum(v10) / len(v10))
        last = parse_dt(t10[0].get("createdAt") or "")
        days = (now - last).days if last else 99
        row = {
            "h": u, "name": a.get("name"), "fol": a.get("followers"), "bio": (a.get("description") or "")[:200],
            "loc": a.get("location") or "", "url": ((((a.get("profile_bio") or {}).get("entities") or {}).get("url") or {}).get("urls") or [{}])[0].get("expanded_url", ""),
            "canDm": a.get("canDm"), "n": len(t10), "med5": med5, "med10": med10, "avg10": avg10, "er": er, "days": days,
            "queries": sorted(hits[u]), "topics": [(t.get("text") or "")[:100] for t in t10[:4]],
        }
        txt = " ".join([row["bio"], row["url"] or "", a.get("name") or ""])
        row["emails"] = sorted(set(EMAIL.findall(txt)))
        row["site"] = bool(row["url"]) and not LINKHUB.search(row["url"])
        row["newsletter"] = bool(NEWS.search(txt))
        row["pass_num"] = med10 > 1000 and er >= 1 and days <= 14
        if row["pass_num"]:
            top = max(t10, key=lambda t: int(t.get("replyCount") or 0))
            row["top_url"] = top.get("url")
            rd = get("/twitter/tweet/replies", {"tweetId": top.get("id")})
            reps = []
            for r in tweets_of(rd)[:15]:
                ra = r.get("author") or {}
                if (ra.get("userName") or "").lower() == u.lower():
                    continue
                reps.append({"u": ra.get("userName"), "loc": ra.get("location") or "", "fol": ra.get("followers"), "t": (r.get("text") or "")[:120]})
            row["replies"] = reps
        results.append(row)

    out = {"errors": ERRS[:20], "n_errors": len(ERRS), "calls": CALLS["n"], "authors": len(authors), "candidates": len(cands), "measured": len(results),
           "passed": [r for r in results if r["pass_num"]], "failed": [{k: r[k] for k in ("h", "med5", "avg10", "er", "days", "fol")} for r in results if not r["pass_num"]]}
    out["failed"] = [dict(f, med10=r["med10"]) for f, r in zip(out["failed"], [r for r in results if not r["pass_num"]])]
    json.dump(out, open(out_path, "w"))
    print("measured", len(results), "passed", len(out["passed"]), "calls", CALLS["n"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
