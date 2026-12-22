"""One-off: run a list of Apify actor calls, each with a hard cost cap, and save the rows."""
from __future__ import annotations

import base64
import html
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

H = {"Authorization": "Bearer " + os.environ.get("APIFY_TOKEN", "")}
B = "https://api.apify.com/v2/"


def run_actor(actor, inp, max_usd, timeout_s=900):
    """Start one actor run, wait for it and return (rows, info). Never retries a started run."""
    r = requests.post(B + "acts/" + actor.replace("/", "~") + "/runs", headers=H, json=inp,
                      params={"maxTotalChargeUsd": max_usd, "timeout": timeout_s}, timeout=60)
    if r.status_code >= 300:
        return [], {"actor": actor, "http": r.status_code, "error": r.text[:400]}
    d, t0 = r.json()["data"], time.time()
    while d["status"] in ("READY", "RUNNING", "TIMING-OUT", "ABORTING") and time.time() - t0 < timeout_s + 60:
        time.sleep(3)
        try:
            d = requests.get(B + "actor-runs/" + d["id"], headers=H, timeout=30).json()["data"]
        except (requests.RequestException, KeyError, ValueError):
            pass
    rows, off = [], 0
    while True:
        page = requests.get(B + f"datasets/{d['defaultDatasetId']}/items", headers=H,
                            params={"offset": off, "limit": 5000, "clean": 1}, timeout=120).json()
        rows += page
        off += len(page)
        if len(page) < 5000:
            break
    return rows, {"actor": actor, "status": d["status"], "message": (d.get("statusMessage") or "")[:300], "rows": len(rows),
                  "usd": d.get("usageTotalUsd"), "events": d.get("chargedEventCounts"), "seconds": round(time.time() - t0)}


def slim(r):
    """Keep only the fields the screening needs, for tweets and profiles from either actor."""
    a = r.get("author") if isinstance(r.get("author"), dict) else None
    p = a or r

    def site(x):
        e = (x.get("profile_bio") or {}).get("entities") or x.get("entities") or {}
        u = (e.get("url") or {}).get("urls") or (e.get("description") or {}).get("urls") or [{}]
        return u[0].get("expanded_url") or ""
    out = {"u": p.get("username") or p.get("userName"), "name": p.get("name"), "bio": p.get("description"), "loc": p.get("location"),
           "fol": p.get("followers"), "fing": p.get("following"), "created": p.get("createdAt") if (a or not r.get("text")) else None,
           "email": p.get("email"), "site": site(p), "pic": p.get("profilePicture"), "dm": p.get("canDm")}
    if r.get("text") is not None:
        out["t"] = {k: r.get(k) for k in ("id", "viewCount", "likeCount", "retweetCount", "replyCount", "quoteCount", "createdAt",
                                          "isReply", "isRetweet", "isPinned", "isQuote", "isQuoteStatus", "inReplyToId", "conversationId")}
        out["t"]["text"] = r["text"][:400]
    out.update({k: r.get(k) for k in ("input", "accountBasedIn", "accountBasedInAccurate", "connectedVia", "sourceTarget", "resultType", "searchTerm") if r.get(k)})
    return out


def fetch_b64(url):
    """Public profile picture as base64, or None."""
    try:
        r = requests.get(url, timeout=20)
        return base64.b64encode(r.content).decode() if r.ok else None
    except requests.RequestException:
        return None


def site_info(url):
    """Title and published contact emails from a creator's own public link page."""
    out = {"url": url, "emails": [], "title": ""}
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        page = html.unescape(r.text)
        found = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}", page)
        out["emails"] = sorted({e.lower() for e in found if not re.search(r"\.(?:png|jpe?g|gif|webp|svg|css|js)$|sentry|example|wixpress", e, re.I)})[:6]
        out["title"] = (re.findall(r"<title[^>]*>([^<]{0,150})", page) or [""])[0]
        out["about"] = (re.findall(r'name="description" content="([^"]{0,300})', page) or [""])[0]
        out["status"] = r.status_code
    except requests.RequestException as e:
        out["error"] = type(e).__name__
    return out


def main(req_path, out_path):
    jobs = json.load(open(req_path))["jobs"]
    with ThreadPoolExecutor(10) as ex:
        res = list(ex.map(lambda j: run_actor(j["actor"], j["input"], j["max_usd"]), jobs))
    pics = json.load(open(req_path)).get("avatars") or {}
    with ThreadPoolExecutor(8) as ex:
        shots = dict(zip(pics, ex.map(fetch_b64, pics.values())))
    if shots:
        jobs, res = [*jobs, {"avatars": True}], [*res, ([], {"status": "avatars", "rows": sum(bool(v) for v in shots.values()), "images": shots})]
    urls = json.load(open(req_path)).get("sites") or {}
    if urls:
        with ThreadPoolExecutor(12) as ex:
            pages = dict(zip(urls, ex.map(site_info, urls.values())))
        jobs, res = [*jobs, {"sites": True}], [*res, ([], {"status": "sites", "pages": pages})]
    json.dump([{"job": j, "info": i, "rows": [slim(x) for x in r]} for j, (r, i) in zip(jobs, res)], open(out_path, "w"))
    for _, i in res:
        print(i.get("actor"), i.get("status"), i.get("rows"), i.get("usd"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
