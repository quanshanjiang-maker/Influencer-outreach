"""One-off, read-only: dump recent mail with each partner address from both mailboxes.

Usage: python scripts/launch_read.py request.json out.json   request.json: [{"handle", "to"}]
"""
import base64
import json
import os
import sys
import time

import requests

API = "https://gmail.googleapis.com/gmail/v1/users/me"


def token(pre):
    c = {"client_id": (os.environ.get(pre + "GOOGLE_CLIENT_ID") or os.environ["GOOGLE_CLIENT_ID"]).strip(),
         "client_secret": (os.environ.get(pre + "GOOGLE_CLIENT_SECRET") or os.environ["GOOGLE_CLIENT_SECRET"]).strip(),
         "refresh_token": os.environ[pre + "GOOGLE_REFRESH_TOKEN"].strip(), "grant_type": "refresh_token"}
    r = requests.post("https://oauth2.googleapis.com/token", data=c, timeout=20)
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def get(h, path, **params):
    for a in range(5):
        r = requests.get(API + path, headers=h, params=params, timeout=30)
        if r.status_code in (403, 429) and "ateLimit" in r.text:
            time.sleep(15 * (a + 1))
            continue
        if not r.ok:
            raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
        return r.json()
    raise RuntimeError("rate limited")


def text(part):
    if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", "replace")
    for p in part.get("parts", []) or []:
        t = text(p)
        if t:
            return t
    return ""


def main(src, dst):
    rows = json.load(open(src))
    boxes = {os.environ["GMAIL_ADDRESS"].strip(): token(""), os.environ["ECHO_GMAIL_ADDRESS"].strip(): token("ECHO_")}
    out = []
    for r in rows:
        for addr, h in boxes.items():
            try:
                q = r.get("q") or f"from:{r['to']} newer_than:3d"
                for m in get(h, "/messages", q=q, maxResults=10, includeSpamTrash="true").get("messages", []):
                    d = get(h, f"/messages/{m['id']}", format="full")
                    hd = {x["name"].lower(): x["value"] for x in d["payload"].get("headers", [])}
                    body = text(d["payload"]) or d.get("snippet", "")
                    # Keep only the new part, not the quoted history.
                    for cut in ("\nOn ", "\n> ", "\n-----Original"):
                        i = body.find(cut)
                        if i > 0:
                            body = body[:i]
                    out.append({"handle": r["handle"], "mailbox": addr, "date": hd.get("date", ""),
                                "subject": hd.get("subject", ""), "labels": d.get("labelIds", []), "text": body.strip()[:1500]})
            except Exception as e:
                out.append({"handle": r["handle"], "mailbox": addr, "error": str(e)[:300]})
        json.dump(out, open(dst, "w"), indent=1)
    json.dump(out, open(dst, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
