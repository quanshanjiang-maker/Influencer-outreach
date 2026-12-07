"""One-off, read-only (12-04): list inbound mail in both mailboxes since 12-03 (spam and trash included)
so new creator replies can be sorted. Sends nothing. Output is encrypted by the workflow."""
import base64
import json
import os
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from outreach.mail.gmail import API, GmailMailbox  # noqa: E402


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
    return "\n".join(out).strip()[:4000]


def box(pre: str) -> GmailMailbox:
    e = os.environ
    return GmailMailbox(e[pre + "GMAIL_ADDRESS"].strip(), "", e.get(pre + "GOOGLE_CLIENT_ID") or e["GOOGLE_CLIENT_ID"],
                        e.get(pre + "GOOGLE_CLIENT_SECRET") or e["GOOGLE_CLIENT_SECRET"], e[pre + "GOOGLE_REFRESH_TOKEN"])


def get(b, url, params):
    for i in range(7):
        r = requests.get(url, headers=b._auth(), params=params, timeout=30)
        if r.status_code in (403, 429, 500, 503) and i < 6:
            time.sleep(min(2 ** i * 4, 60))
            continue
        if not r.ok:
            raise RuntimeError(f"{r.status_code} {r.text[:300]}")
        return r.json()


def scan(b: GmailMailbox, label: str) -> list:
    me = b.address.lower()
    ids, token = [], None
    while True:
        p = {"q": "after:2026/11/30", "includeSpamTrash": "true", "maxResults": 500}
        if token:
            p["pageToken"] = token
        j = get(b, f"{API}/messages", p)
        ids += [m["id"] for m in j.get("messages", [])]
        token = j.get("nextPageToken")
        if not token or len(ids) > 3000:
            break
    out, subj_cache = [], {}
    errs = 0
    for mid in ids:
        time.sleep(0.25)
        try:
            m = get(b, f"{API}/messages/{mid}", {"format": "full"})
        except Exception as e:
            errs += 1
            if errs <= 3:
                print(label, "message failed:", str(e)[:300])
                out.append({"mailbox": label, "error": "message: " + str(e)[:300]})
            continue
        h = b._headers(m)
        sender = h.get("from", "")
        if me in sender.lower() or "SENT" in m.get("labelIds", []):
            continue
        tid = m.get("threadId", "")
        if tid not in subj_cache:
            try:
                t = get(b, f"{API}/threads/{tid}", {"format": "full"})
            except Exception:
                t = {}
            msgs = t.get("messages", [])
            first = b._headers(msgs[0]) if msgs else {}
            ours = [b._headers(x).get("to", "") for x in msgs if "SENT" in x.get("labelIds", [])]
            subj_cache[tid] = {"first_subject": first.get("subject", ""), "first_from": first.get("from", ""),
                               "we_sent_to": ours[:3], "n": len(msgs)}
        out.append({"mailbox": label, "id": mid, "thread_id": tid, "from": sender, "to": h.get("to", ""),
                    "date": h.get("date", ""), "subject": h.get("subject", ""), "labels": m.get("labelIds", []),
                    "thread": subj_cache[tid], "text": strip_quote(text_of(m.get("payload", {}))) or m.get("snippet", "")})
    print(label, "messages", len(ids), "inbound kept", len(out), "errors", errs)
    out.append({"mailbox": label, "error": f"summary: listed {len(ids)}, kept {len(out)}, errors {errs}"})
    return out


def thread_dump(b, tid):
    t = get(b, f"{API}/threads/{tid}", {"format": "full"})
    return [{"from": b._headers(m).get("from", ""), "date": b._headers(m).get("date", ""), "labels": m.get("labelIds", []),
             "text": strip_quote(text_of(m.get("payload", {})))[:1500]} for m in t.get("messages", [])]


if __name__ == "__main__" and os.environ.get("THREAD_ID"):
    json.dump(thread_dump(box(""), os.environ["THREAD_ID"]), open(sys.argv[1], "w"))
    sys.exit(0)

if __name__ == "__main__":
    res = []
    for pre, label in (("ECHO_", "echo"), ("", "h2oh")):
        try:
            res += scan(box(pre), label)
        except Exception as e:
            print(label, "failed:", type(e).__name__, str(e)[:200])
            res.append({"mailbox": label, "error": type(e).__name__ + ": " + str(e)[:400]})
    json.dump(res, open(sys.argv[1], "w"))
