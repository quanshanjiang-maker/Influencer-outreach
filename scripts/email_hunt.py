"""One-off, read-only: look for public contact emails for a list of X creators.

Sources, in order (all public data, nothing is sent to the creators):
1. Resolve each creator's X bio link (t.co) and read that page, plus /contact and /about
   on their own domain, and the non-social links on link-in-bio pages.
2. YouTube channel descriptions (YouTube Data API) when the bio link is a YouTube channel/video.
3. EasyKOL creator profile lookup (GET /external/v1/kol?url=https://x.com/<handle>).
4. Hunter domain search on the creator's own domain (capped by HUNTER_MAX).
Writes one JSON object: {handle: {"final_url", "found": [{email, source, url}], ...}, "_meta": {...}}.
"""
import json
import os
import re
import sys
import time
from urllib.parse import urlparse, quote

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from outreach.emails import emails_in_text  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
SOCIAL = ("x.com", "twitter.com", "instagram.com", "tiktok.com", "youtube.com", "youtu.be", "facebook.com",
          "linkedin.com", "threads.net", "t.co", "calendly.com", "cal.com", "whop.com", "skool.com",
          "t.me", "wa.link", "wa.me", "apple.com", "google.com", "spotify.com", "typeform.com")
LINKPAGES = ("linktr.ee", "bio.link", "beacons.ai", "stan.store", "lnk.bio", "carrd.co", "passionfroot",
             "nestuge", "intro.co", "linkin.bio", "hoo.be", "solo.to", "tinyurl.com", "mentorpass")
HUNTER_MAX = int(os.environ.get("HUNTER_MAX", "30"))


def host(u):
    h = urlparse(u).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def get(u, timeout=15):
    try:
        r = requests.get(u, headers=UA, timeout=timeout, allow_redirects=True)
        return r.url, (r.text if r.status_code < 400 else "")
    except requests.RequestException:
        return u, ""


def resolve_tco(code):
    final, html = get("https://t.co/" + code)
    if host(final) == "t.co":
        m = re.search(r'URL=([^"\'>]+)', html) or re.search(r'location\.replace\("([^"]+)"', html)
        if m:
            final, html = get(m.group(1).replace("\\/", "/"))
    return final, html


def page_emails(html):
    return emails_in_text(html.replace("mailto:", " ").replace("%40", "@"))


def crawl(final, html):
    found = []
    for e in page_emails(html):
        found.append({"email": e, "source": "website", "url": final})
    h = host(final)
    if found or not h:
        return found
    extra = []
    links = set(re.findall(r'href="(https?://[^"#]+)"', html))
    if any(k in h for k in LINKPAGES):
        extra += [l for l in links if not any(host(l).endswith(s) for s in SOCIAL) and host(l) != h][:8]
    elif not any(h.endswith(s) for s in SOCIAL):
        p = urlparse(final)
        base = f"{p.scheme}://{p.netloc}"
        extra += [base + x for x in ("/contact", "/contact-us", "/about", "/pages/contact", "/work-with-me")]
    for u in extra:
        fu, t = get(u)
        for e in page_emails(t):
            found.append({"email": e, "source": "website", "url": fu})
        if found:
            break
        if any(k in h for k in LINKPAGES) and not any(host(fu).endswith(s) for s in SOCIAL):
            p = urlparse(fu)
            for path in ("/contact", "/about"):
                cu, ct = get(f"{p.scheme}://{p.netloc}{path}")
                for e in page_emails(ct):
                    found.append({"email": e, "source": "website", "url": cu})
                if found:
                    return found
    return found


def youtube(final):
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key or not any(host(final).endswith(s) for s in ("youtube.com", "youtu.be")):
        return []
    api = "https://www.googleapis.com/youtube/v3/"
    p = urlparse(final)
    params = {"part": "snippet", "key": key}
    vid = None
    if host(final) == "youtu.be":
        vid = p.path.strip("/")
    elif p.path.startswith("/watch"):
        m = re.search(r"v=([\w-]+)", p.query)
        vid = m.group(1) if m else None
    if vid:
        r = requests.get(api + "videos", params={"part": "snippet", "id": vid, "key": key}, timeout=15).json()
        items = r.get("items") or []
        if not items:
            return []
        params["id"] = items[0]["snippet"]["channelId"]
    elif p.path.startswith("/@"):
        params["forHandle"] = p.path.split("/")[1]
    elif p.path.startswith("/channel/"):
        params["id"] = p.path.split("/")[2]
    else:
        return []
    r = requests.get(api + "channels", params=params, timeout=15).json()
    out = []
    for it in r.get("items") or []:
        for e in emails_in_text(it["snippet"].get("description", "")):
            out.append({"email": e, "source": "youtube", "url": final})
    return out


def easykol(handle, meta):
    k, em = os.environ.get("EASYKOL_API_KEY"), os.environ.get("EASYKOL_API_EMAIL")
    if not k or not em:
        return []
    s = requests.Session()
    s.headers.update({"ek-api-key": k, "ek-api-email": em})
    try:
        r = s.get("https://app.easykol.com/external/v1/kol",
                  params={"url": f"https://x.com/{handle}"}, timeout=40)
        body = r.json()
    except (requests.RequestException, ValueError) as e:
        meta.setdefault("easykol_errors", []).append(f"{handle}: {e}")
        return []
    if body.get("statusCode") != 1000:
        meta.setdefault("easykol_errors", []).append(f"{handle}: {body.get('statusCode')} {body.get('message')}")
        return []
    d = body.get("data") or {}
    cand = []
    for key in ("email", "contactEmail", "contact_email", "emails"):
        v = d.get(key)
        if isinstance(v, str):
            cand.append(v)
        elif isinstance(v, list):
            cand += [x for x in v if isinstance(x, str)]
    out = []
    for e in emails_in_text(" ".join(cand)):
        out.append({"email": e, "source": "easykol", "url": ""})
    meta.setdefault("easykol_keys", sorted(d.keys()))
    return out


def easykol_quota():
    k, em = os.environ.get("EASYKOL_API_KEY"), os.environ.get("EASYKOL_API_EMAIL")
    if not k or not em:
        return None
    try:
        return requests.get("https://app.easykol.com/external/v1/quota",
                            headers={"ek-api-key": k, "ek-api-email": em}, timeout=20).json().get("data")
    except (requests.RequestException, ValueError):
        return None


def hunter(domain, meta):
    key = os.environ.get("HUNTER_API_KEY")
    if not key or meta.get("hunter_calls", 0) >= HUNTER_MAX:
        return []
    meta["hunter_calls"] = meta.get("hunter_calls", 0) + 1
    try:
        r = requests.get("https://api.hunter.io/v2/domain-search",
                         params={"domain": domain, "api_key": key, "limit": 10}, timeout=20)
        if r.status_code != 200:
            meta.setdefault("hunter_errors", []).append(f"{domain}: HTTP {r.status_code}")
            return []
        emails = (r.json().get("data") or {}).get("emails") or []
    except (requests.RequestException, ValueError) as e:
        meta.setdefault("hunter_errors", []).append(f"{domain}: {e}")
        return []
    return [{"email": e["value"].lower(), "source": "hunter", "url": domain,
             "name": f"{e.get('first_name') or ''} {e.get('last_name') or ''}".strip(),
             "position": e.get("position") or "", "confidence": e.get("confidence")}
            for e in emails if e.get("value")]


def main(req_path, out_path):
    req = json.load(open(req_path))
    meta = {"easykol_quota_before": easykol_quota()}
    out = {}
    for h in req["handles"]:
        rec = {"final_url": "", "found": []}
        code = req["tco"].get(h)
        if code:
            final, html = resolve_tco(code)
            rec["final_url"] = final
            rec["found"] += crawl(final, html)
            rec["found"] += youtube(final)
            d = host(final)
            if (not rec["found"] and d and not any(d.endswith(s) for s in SOCIAL)
                    and not any(k in d for k in LINKPAGES)):
                rec["found"] += hunter(".".join(d.split(".")[-3:]) if d.endswith(".com.au") else
                                       ".".join(d.split(".")[-2:]), meta)
        rec["found"] += easykol(h, meta)
        out[h] = rec
        time.sleep(0.7)
    meta["easykol_quota_after"] = easykol_quota()
    out["_meta"] = meta
    json.dump(out, open(out_path, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
