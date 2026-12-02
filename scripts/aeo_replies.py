"""One-off: read replies to the AEO Desk outreach threads in the tool's Gmail mailbox.

Usage: python scripts/aeo_replies.py req.json out.json
req.json: [{"handle", "to", "thread_id"}]. Reads each thread, plus inbox mail from the same
addresses/domains that arrived in a different thread. Output holds only those messages.
"""
import base64
import json
import os
import sys
import time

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

    def get(url, params):
        for i in range(3):
            r = requests.get(url, headers=box._auth(), params=params, timeout=20)
            if r.status_code in (403, 429) and i < 2:
                time.sleep(2 ** i * 3)
                continue
            if not r.ok:
                raise RuntimeError(f"{r.status_code} {r.text[:300]}")
            return r.json()

    def full(mid):
        return get(f"{API}/messages/{mid}", {"format": "full"})

    errors = []
    for r in rows:
        if not r.get("thread_id"):
            continue
        try:
            t = get(f"{API}/threads/{r['thread_id']}", {"format": "full"})
            for m in t.get("messages", []):
                add(r["handle"], m, "thread")
        except Exception as e:
            errors.append({"handle": r["handle"], "error": str(e)[:200]})
    # Inbound sweep: list every message from the last few days (inbox, spam, all tabs) and
    # match the sender to a row by address or company domain. Search with q= was rate limited
    # (403) on this mailbox, so fall back to a plain listing and filter here.
    by_addr = {r["to"].lower(): r["handle"] for r in rows}
    by_dom = {r["to"].lower().split("@")[-1]: r["handle"] for r in rows
              if r["to"].lower().split("@")[-1] not in FREE}
    ids, token = [], None
    cutoff = time.time() - 4 * 86400
    try:
        while len(ids) < 1500:
            params = {"maxResults": 500, "includeSpamTrash": "true"}
            if token:
                params["pageToken"] = token
            j = get(f"{API}/messages", params)
            ids += [m["id"] for m in j.get("messages", [])]
            token = j.get("nextPageToken")
            if not token:
                break
            last = get(f"{API}/messages/{ids[-1]}", {"format": "minimal"})
            if int(last.get("internalDate", "0")) / 1000 < cutoff:
                break
    except Exception as e:
        errors.append({"handle": "inbox_list", "error": str(e)[:300]})
    unmatched = []
    for mid in ids:
        if mid in seen:
            continue
        try:
            m = get(f"{API}/messages/{mid}", {"format": "metadata", "metadataHeaders": ["From", "Subject"]})
        except Exception as e:
            errors.append({"handle": "msg", "error": str(e)[:200]})
            continue
        if int(m.get("internalDate", "0")) / 1000 < cutoff or "SENT" in m.get("labelIds", []):
            continue
        sender = box._headers(m).get("from", "")
        addr = sender.split("<")[-1].strip("> ").lower()
        handle = by_addr.get(addr) or by_dom.get(addr.split("@")[-1])
        if handle:
            try:
                fm = full(mid)
            except Exception as e:
                errors.append({"handle": handle, "error": "full: " + str(e)[:300]})
                fm = dict(m, snippet=m.get("snippet", ""))
            add(handle, fm, "sweep:" + ",".join(x for x in m.get("labelIds", []) if x in ("SPAM", "INBOX", "TRASH", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES", "CATEGORY_SOCIAL")))
        elif "mailer-daemon" in addr or "postmaster" in addr:
            try:
                fm = full(mid)
            except Exception:
                fm = m
            body = (text_of(fm.get("payload", {})) + fm.get("snippet", "")).lower()
            hit = [r["handle"] for r in rows if r["to"].lower() in body]
            if hit:
                add(hit[0], fm, "bounce")
        elif me not in addr:
            unmatched.append({"from": sender, "subject": box._headers(m).get("subject", ""),
                              "labels": m.get("labelIds", [])})
    errors.append({"handle": "_sweep", "error": f"{me} listed {len(ids)}", "unmatched": unmatched[:80]})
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
