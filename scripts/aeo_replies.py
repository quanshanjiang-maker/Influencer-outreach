"""One-off: read replies to the AEO Desk outreach threads in the tool's Gmail mailbox.

Usage: python scripts/aeo_replies.py req.json out.json
req.json: [{"handle", "to", "thread_id"}]. Reads each thread, plus inbox mail from the same
addresses/domains that arrived in a different thread. Output holds only those messages.
"""
import base64
import json
import os
import sys

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from outreach.mail.gmail import API, GmailMailbox  # noqa: E402

FREE = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "proton.me", "protonmail.com"}


def text_of(part: dict) -> str:
    if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(part["body"]["data"] + "==").decode("utf-8", "replace")
    for p in part.get("parts", []) or []:
        t = text_of(p)
        if t:
            return t
    return ""


def strip_quote(t: str) -> str:
    out = []
    for line in t.splitlines():
        s = line.strip()
        if s.startswith(">") or (s.startswith("On ") and s.endswith("wrote:")):
            break
        out.append(line)
    return "\n".join(out).strip()[:2000]


def check(rows: list, box: GmailMailbox):
    me = box.address.lower()
    seen, out = set(), []

    def add(handle, m, how):
        if m["id"] in seen:
            return
        h = box._headers(m)
        sender = h.get("from", "")
        if me in sender.lower() or "SENT" in m.get("labelIds", []):
            return
        seen.add(m["id"])
        out.append({"handle": handle, "how": how, "from": sender, "date": h.get("date", ""),
                    "subject": h.get("subject", ""), "thread_id": m.get("threadId", ""),
                    "bounce": box.looks_like_bounce(sender, h.get("subject", "")),
                    "text": strip_quote(text_of(m.get("payload", {}))) or m.get("snippet", "")})

    def full(mid):
        r = requests.get(f"{API}/messages/{mid}", headers=box._auth(), params={"format": "full"}, timeout=20)
        r.raise_for_status()
        return r.json()

    errors = []
    for r in rows:
        if not r.get("thread_id"):
            continue
        try:
            t = requests.get(f"{API}/threads/{r['thread_id']}", headers=box._auth(),
                             params={"format": "full"}, timeout=20)
            t.raise_for_status()
            for m in t.json().get("messages", []):
                add(r["handle"], m, "thread")
        except Exception as e:
            errors.append({"handle": r["handle"], "error": str(e)[:200]})
    # Replies that started a new thread: search by address / company domain.
    for r in rows:
        addr = r["to"].lower()
        dom = addr.split("@")[-1]
        q = f"from:{dom} newer_than:7d" if dom not in FREE else f"from:{addr} newer_than:7d"
        try:
            s = requests.get(f"{API}/messages", headers=box._auth(), params={"q": q, "maxResults": 10}, timeout=20)
            s.raise_for_status()
            for m in s.json().get("messages", []):
                if m["id"] not in seen:
                    add(r["handle"], full(m["id"]), "new_thread")
        except Exception as e:
            errors.append({"handle": r["handle"], "error": str(e)[:200]})
    # Bounces come from the mail system, not the creator: match by the address in the text.
    try:
        s = requests.get(f"{API}/messages", headers=box._auth(), timeout=20,
                         params={"q": "from:(mailer-daemon OR postmaster) newer_than:3d", "maxResults": 50})
        s.raise_for_status()
        for m in s.json().get("messages", []):
            if m["id"] in seen:
                continue
            fm = full(m["id"])
            body = (text_of(fm.get("payload", {})) + fm.get("snippet", "")).lower()
            hit = [r["handle"] for r in rows if r["to"].lower() in body]
            if hit:
                add(hit[0], fm, "bounce")
    except Exception as e:
        errors.append({"handle": "bounces", "error": str(e)[:200]})
    return out, errors


def main(src: str, dst: str) -> None:
    rows = json.load(open(src))
    out, errors = [], []
    # Rows with "mailbox": "echo" were sent from the ECHO_* mailbox (echo@frevana.com).
    for key in sorted({r.get("mailbox", "") for r in rows}):
        pre = "ECHO_" if key == "echo" else ""
        try:
            box = GmailMailbox(os.environ[pre + "GMAIL_ADDRESS"].strip(), "", (os.environ.get(pre + "GOOGLE_CLIENT_ID") or os.environ["GOOGLE_CLIENT_ID"]),
                               (os.environ.get(pre + "GOOGLE_CLIENT_SECRET") or os.environ["GOOGLE_CLIENT_SECRET"]),
                               os.environ[pre + "GOOGLE_REFRESH_TOKEN"])
            o, e = check([r for r in rows if r.get("mailbox", "") == key], box)
        except Exception as ex:  # e.g. the echo mailbox is not connected yet
            o, e = [], [{"handle": f"mailbox:{key or 'default'}", "error": str(ex)[:200]}]
        out += o
        errors += e
    dns = {}
    for name in ["frevana.com", "_dmarc.frevana.com", "google._domainkey.frevana.com",
                 "h2ohstudio.com", "_dmarc.h2ohstudio.com", "google._domainkey.h2ohstudio.com"]:
        try:
            d = requests.get("https://dns.google/resolve", params={"name": name, "type": "TXT"}, timeout=10).json()
            dns[name] = [a.get("data", "")[:120] for a in d.get("Answer", [])]
        except Exception as e:
            dns[name] = [f"error: {e}"[:120]]
    json.dump({"checked": len(rows), "replies": out, "errors": errors, "dns": dns}, open(dst, "w"),
              ensure_ascii=False, indent=1)
    print(f"checked {len(rows)}, replies {len(out)}, errors {len(errors)}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
