"""One-off, read-only: find public contact emails on creators' own sites, then Hunter (capped) for the rest."""
import json
import os
import re
import sys

import requests

API = "https://api.hunter.io/v2/"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
BAD = ("example.", "sentry", "wixpress", "domain.com", "email.com", ".png", ".jpg", ".webp", ".svg", "godaddy", "@2x")
UA = {"User-Agent": "Mozilla/5.0 (compatible; contact-lookup/1.0)"}


def scrape(url):
    found = []
    base = url.rstrip("/")
    root = re.match(r"https?://[^/]+", base).group(0)
    for u in [base, root, root + "/contact", root + "/about"]:
        try:
            r = requests.get(u, headers=UA, timeout=15)
        except Exception:  # noqa: BLE001
            continue
        if r.status_code != 200:
            continue
        for m in EMAIL.findall(r.text.replace("%40", "@")):
            m = m.lower().strip(".")
            if not any(b in m for b in BAD) and m not in found:
                found.append(m)
        if found:
            break
    return found


def hunter(r, key):
    parts = r["name"].split()
    if r["mode"] == "finder" and len(parts) >= 2:
        params = {"domain": r["domain"], "first_name": parts[0], "last_name": parts[-1], "api_key": key}
        url = API + "email-finder"
    else:
        params = {"domain": r["domain"], "limit": 10, "api_key": key}
        url = API + "domain-search"
    resp = requests.get(url, params=params, timeout=30)
    body = resp.json()
    if resp.status_code != 200:
        return resp.status_code, json.dumps(body.get("errors"))[:200], []
    d = body.get("data") or {}
    if url.endswith("email-finder"):
        res = [{"email": d.get("email"), "score": d.get("score"),
                "status": (d.get("verification") or {}).get("status")}] if d.get("email") else []
    else:
        res = [{"email": e.get("value"), "score": e.get("confidence"), "type": e.get("type"),
                "name": f"{e.get('first_name') or ''} {e.get('last_name') or ''}".strip(),
                "position": e.get("position")} for e in d.get("emails") or []]
    return 200, "", res


def main(req_path, out_path):
    req = json.load(open(req_path))
    key = os.environ.get("HUNTER_API_KEY")
    out = {"_meta": {"key_set": bool(key), "calls": 0, "errors": []}, "rows": {}}
    for r in req["rows"]:
        row = {"site": scrape(r["url"]) if r["scrape"] else [], "hunter": None}
        if not row["site"] and r["hunter"] and key and out["_meta"]["calls"] < req["max_calls"]:
            out["_meta"]["calls"] += 1
            try:
                code, err, res = hunter(r, key)
                row["hunter"] = res
                if code != 200:
                    out["_meta"]["errors"].append(f"{r['handle']}: HTTP {code} {err}")
                    if code in (401, 403, 429):
                        out["_meta"]["calls"] = req["max_calls"]
            except Exception as e:  # noqa: BLE001
                out["_meta"]["errors"].append(f"{r['handle']}: {e}")
        out["rows"][r["handle"]] = row
    json.dump(out, open(out_path, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
