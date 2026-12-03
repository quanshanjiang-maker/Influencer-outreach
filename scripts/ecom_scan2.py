"""One-off, round 2: stats + reply samples for a given list of X handles (snowball from good
reply sections), then email lookup (bio -> website -> Hunter -> MillionVerifier) for the
passing ones and for an extra email-only list. Input/output are encrypted by the workflow.

Usage: python scripts/ecom_scan2.py request.json out.json
request.json: {"profiles": [handles], "email_only": [handles]}
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import sys
from urllib.parse import urlparse

import requests

sys.path.insert(0, os.path.dirname(__file__))
import ecom_scan as E  # noqa: E402

HUNTER = os.environ.get("HUNTER_API_KEY")
MV = os.environ.get("MILLIONVERIFIER_API_KEY")
HUNTER_MAX = 90
hunter_used = 0
SOCIAL = ("x.com", "twitter.com", "instagram.com", "tiktok.com", "youtube.com", "youtu.be", "facebook.com",
          "linkedin.com", "threads.net", "t.co", "linktr.ee", "beacons.ai", "bio.link", "stan.store", "carrd.co",
          "lnk.bio", "skool.com", "calendly.com", "substack.com", "apple.com", "spotify.com", "amazon.com", "shopify.com")


def profile(handle):
    d = E.get("/twitter/user/info", {"userName": handle})
    return E.user_rec(d.get("data") or {})


def host(url):
    h = urlparse(url if "://" in url else "https://" + url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def hunter(domain, name):
    global hunter_used
    out = {}
    if not HUNTER or hunter_used >= HUNTER_MAX:
        return out
    parts = [p for p in (name or "").replace("|", " ").split() if p.isalpha()]
    if len(parts) >= 2:
        hunter_used += 1
        try:
            r = requests.get("https://api.hunter.io/v2/email-finder", timeout=20,
                             params={"domain": domain, "first_name": parts[0], "last_name": parts[-1], "api_key": HUNTER})
            dd = (r.json().get("data") or {}) if r.status_code == 200 else {}
            if dd.get("email"):
                out["finder"] = {"email": dd["email"].lower(), "score": dd.get("score")}
        except Exception:
            pass
    if "finder" not in out and hunter_used < HUNTER_MAX:
        hunter_used += 1
        try:
            r = requests.get("https://api.hunter.io/v2/domain-search", timeout=20,
                             params={"domain": domain, "limit": 5, "api_key": HUNTER})
            em = (r.json().get("data") or {}).get("emails") or [] if r.status_code == 200 else []
            out["domain"] = [{"email": e["value"].lower(), "type": e.get("type"), "conf": e.get("confidence"),
                              "name": f"{e.get('first_name') or ''} {e.get('last_name') or ''}".strip()} for e in em[:5]]
        except Exception:
            pass
    return out


def verify(email):
    if not MV:
        return "unverified"
    try:
        r = requests.get("https://api.millionverifier.com/api/v3/", params={"api": MV, "email": email, "timeout": 10},
                         timeout=25)
        return str(r.json().get("result") or "unknown").lower()
    except Exception:
        return "error"


def email_lookup(p):
    found = list(p.get("emails") or [])
    site = p.get("website") or ""
    if site and host(site) not in SOCIAL and not any(host(site).endswith(s) for s in SOCIAL):
        found += [e for e in E.site_emails(site) if e not in found]
    p["site_emails_all"] = found
    if not found and site:
        h = host(site)
        if h and not any(h.endswith(s) for s in SOCIAL):
            p["hunter"] = hunter(h, p.get("name"))
    cands = list(found)
    hu = p.get("hunter") or {}
    if hu.get("finder"):
        cands.append(hu["finder"]["email"])
    for e in hu.get("domain") or []:
        cands.append(e["email"])
    p["verified"] = {e: verify(e) for e in cands[:4]}


def main(src, dst):
    req = json.load(open(src))
    hs = req["profiles"]
    with cf.ThreadPoolExecutor(6) as ex:
        profs = list(ex.map(profile, hs))
    profs = [p for p in profs if p.get("handle")]
    with cf.ThreadPoolExecutor(6) as ex:
        for p, s in zip(profs, ex.map(lambda p: E.stats(p["handle"]), profs)):
            p["stats"] = s

    def ok(p):
        s = p["stats"]
        return (p["followers"] >= 1000 and s.get("posts", 0) >= 3 and s["median"] >= 300
                and s.get("days_since_post") is not None and s["days_since_post"] <= 14 and s["ecom_share"] >= 0.35)
    passed = [p for p in profs if ok(p)]
    for p in passed:
        rows = sorted([r for r in p["stats"]["_rows"] if r["replies"] >= 4], key=lambda r: -r["replies"])[:2]
        p["reply_check"] = [{"post": r["url"], "post_text": r["text"][:120], "replies": E.replies(r["id"], p["handle"])}
                            for r in rows]
    for p in profs:
        p["stats"].pop("_rows", None)
    extra = [p for p in (profile(h) for h in req.get("email_only", [])) if p.get("handle")]
    for p in passed + extra:
        email_lookup(p)
    out = {"calls": E.CALLS, "hunter_used": hunter_used, "passed": passed, "email_only": extra,
           "failed": [{"handle": p["handle"], "followers": p["followers"],
                       "stats": {k: v for k, v in p["stats"].items() if k != "sample"}} for p in profs if p not in passed]}
    json.dump(out, open(dst, "w"), ensure_ascii=False)
    print(f"done: {len(profs)} profiles, {len(passed)} passed, {E.CALLS} calls, hunter {hunter_used}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
