"""One-off, round 4: deeper personal-email lookup for a fixed list of creators.

Sources per creator: every bio/site URL (home + contact/about/policy pages, Shopify paths),
link-in-bio pages and the sites they link to, YouTube channel descriptions, podcast RSS owner
emails (iTunes Search), the creator's own posts mentioning email, and web search snippets.
Also lists name-pattern guesses on the creator's own domain with an MX check (unverified).
Input/output encrypted by the workflow.

Usage: python scripts/ecom_emails2.py request.json out.json
request.json: {"targets": [{"handle", "name", "urls": [...]}]}
"""
from __future__ import annotations

import concurrent.futures as cf
import html as H
import json
import os
import re
import sys
import urllib.parse

import requests

sys.path.insert(0, os.path.dirname(__file__))
import ecom_scan as E  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
SOCIAL = ("x.com", "twitter.com", "instagram.com", "tiktok.com", "facebook.com", "linkedin.com", "threads.net",
          "t.co", "calendly.com", "cal.com", "discord.gg", "wa.me", "apple.com", "spotify.com", "iclosed.io")
LINKPAGES = ("linktr.ee", "beacons.ai", "bio.link", "stan.store", "lnk.bio", "linkin.bio", "intro.co")
EXTRA_PATHS = ("/contact", "/contact-us", "/about", "/pages/contact", "/pages/about", "/work-with-me",
               "/sponsor", "/advertise", "/privacy-policy", "/policies/privacy-policy", "/team")
GENERIC = re.compile(r"^(hello|hi|info|support|contact|team|help|sales|admin|press|partners|client|office|hey|"
                     r"care|service|billing|careers|jobs|news|marketing|media|privacy|legal|noreply|no-reply)@")
PLACEHOLDER = re.compile(r"(you@|your@|name@|john@doe|alex@smith|jane@|user@|email@|test@|@company\.com|@yourbrand|"
                         r"@example|@sentry|@wix|@domain\.|keenthemes|@cal\.com|@email\.com|@mail\.com$)")


def host(u):
    h = urllib.parse.urlparse(u if "://" in u else "https://" + u).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def fetch(u, n=900000):
    try:
        r = requests.get(u, headers=UA, timeout=12, allow_redirects=True)
        if r.status_code >= 400:
            return r.url, ""
        return r.url, r.text[:n]
    except Exception:
        return u, ""


def emails_in(t):
    t = H.unescape(t or "").replace("[at]", "@").replace("(at)", "@").replace(" [dot] ", ".").replace("\\u0040", "@")
    out = []
    for m in E.EMAIL.findall(t):
        m = m.strip(".").lower()
        if not E.BAD_EMAIL.search(m) and not PLACEHOLDER.search(m) and m not in out:
            out.append(m)
    return out


def crawl_site(url, src, hits):
    base, page = fetch(url)
    if not page:
        return []
    for e in emails_in(page):
        hits.setdefault(e, set()).add(src + ":" + host(base))
    links = set(re.findall(r'href=["\']([^"\']+)', page))
    sub = [x for x in links if re.search(r"(contact|about|work-with|sponsor|advertis|hire|partner|team|press)", x, re.I)]
    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(base))
    for u in list(dict.fromkeys([urllib.parse.urljoin(base, x) for x in sub][:5] + [root + p for p in EXTRA_PATHS])):
        if host(u) != host(base):
            continue
        _, t = fetch(u)
        for e in emails_in(t):
            hits.setdefault(e, set()).add(src + ":" + u.replace("https://", "")[:60])
    return [x for x in links if x.startswith("http")]


def youtube(url, hits):
    u = url.rstrip("/")
    if "/watch" in u:
        return
    _, t = fetch(u + "/about")
    for e in emails_in(t):
        hits.setdefault(e, set()).add("youtube")


def podcasts(name, hits, notes):
    if not name or len(name.split()) < 2:
        return
    last = name.split()[-1].lower()
    try:
        r = requests.get("https://itunes.apple.com/search", params={"term": name, "media": "podcast", "limit": 8},
                         timeout=15).json()
    except Exception:
        return
    for p in r.get("results") or []:
        who = (p.get("artistName", "") + " " + p.get("collectionName", "")).lower()
        if last not in who or not p.get("feedUrl"):
            continue
        _, feed = fetch(p["feedUrl"], 400000)
        owner = re.findall(r"<itunes:email>\s*([^<\s]+)\s*</itunes:email>", feed)
        notes.append({"podcast": p.get("collectionName"), "by": p.get("artistName"), "owner_email": owner[:2]})
        for e in owner:
            e = e.lower()
            if not PLACEHOLDER.search(e):
                hits.setdefault(e, set()).add("podcast:" + p.get("collectionName", "")[:40])


def own_posts(handle, hits):
    q = f'from:{handle} (email OR gmail OR "reach me" OR inbox OR "@")'
    try:
        d = E.get("/twitter/tweet/advanced_search", {"query": q, "queryType": "Latest"})
    except Exception:
        return
    for t in (d.get("tweets") or [])[:40]:
        for e in emails_in(t.get("text", "")):
            hits.setdefault(e, set()).add("x_post:" + str(t.get("id")))


def web_search(name, handle, hits, notes):
    qs = [f'"{name}" email', f'"{handle}" email'] if name else [f'"{handle}" email']
    for q in qs:
        for eng, url in (("ddg", "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(q)),
                         ("bing", "https://www.bing.com/search?q=" + urllib.parse.quote(q))):
            _, t = fetch(url, 600000)
            notes.append({"engine": eng, "q": q, "len": len(t)})
            text = re.sub(r"<[^>]+>", " ", t)
            for e in emails_in(text):
                hits.setdefault(e, set()).add(f"search:{eng}")


def mx(domain):
    try:
        d = requests.get("https://dns.google/resolve", params={"name": domain, "type": "MX"}, timeout=10).json()
        return [a["data"] for a in d.get("Answer") or []][:2]
    except Exception:
        return []


def one(t):
    hits, notes = {}, []
    urls = [u for u in t.get("urls") or [] if u]
    seen_hosts = set()
    for u in list(urls):
        h = host(u)
        if any(h == s or h.endswith("." + s) for s in SOCIAL):
            continue
        if "youtube.com" in h or "youtu.be" in h:
            youtube(u, hits)
            continue
        if h in seen_hosts:
            continue
        seen_hosts.add(h)
        out = crawl_site(u, "site", hits)
        if any(h.endswith(lp) for lp in LINKPAGES) or "beehiiv" in h or "substack" in h:
            for x in out:
                hx = host(x)
                if hx in seen_hosts or any(hx == s or hx.endswith("." + s) for s in SOCIAL + LINKPAGES):
                    continue
                if "youtube" in hx:
                    youtube(x, hits)
                    continue
                seen_hosts.add(hx)
                if len(seen_hosts) > 6:
                    break
                crawl_site(x, "linked", hits)
    podcasts(t.get("name"), hits, notes)
    own_posts(t["handle"], hits)
    web_search(t.get("name"), t["handle"], hits, notes)
    guesses = []
    name = (t.get("name") or "").split()
    if name:
        first = re.sub(r"[^a-z]", "", name[0].lower())
        lastn = re.sub(r"[^a-z]", "", name[-1].lower()) if len(name) > 1 else ""
        for h in sorted(seen_hosts):
            if any(h.endswith(s) for s in LINKPAGES + ("beehiiv.com", "substack.com", "youtube.com")):
                continue
            m = mx(h)
            if first and m:
                g = [f"{first}@{h}"] + ([f"{first}.{lastn}@{h}", f"{first[0]}{lastn}@{h}"] if lastn else [])
                guesses.append({"domain": h, "mx": m, "patterns": g})
    res = [{"email": e, "sources": sorted(s), "generic": bool(GENERIC.match(e))} for e, s in hits.items()]
    return {"handle": t["handle"], "name": t.get("name"), "found": res, "guesses": guesses, "notes": notes}


def main(src, dst):
    req = json.load(open(src))
    with cf.ThreadPoolExecutor(5) as ex:
        out = list(ex.map(one, req["targets"]))
    json.dump({"calls": E.CALLS, "targets": out}, open(dst, "w"), ensure_ascii=False)
    print(f"done: {len(out)} targets, {E.CALLS} calls", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
