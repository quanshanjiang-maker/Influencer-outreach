"""One-off, read-only: dump every thread since 11-20 that has a reply from someone else (both mailboxes, spam/trash
included), with all messages including ours, so interview threads can be summarised. Sends nothing."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from inbox_scan import API, box, get, strip_quote, text_of  # noqa: E402

SKIP = ("quote post", "dmarc", "delivery status", "invoice", "google", "tiktok")


def dump(b, label):
    me = b.address.lower()
    ids, token = [], None
    while True:
        p = {"q": "after:2026/11/20 -from:me", "includeSpamTrash": "true", "maxResults": 500}
        if token:
            p["pageToken"] = token
        j = get(b, f"{API}/messages", p)
        ids += [m["threadId"] for m in j.get("messages", [])]
        token = j.get("nextPageToken")
        if not token:
            break
    out = []
    for tid in dict.fromkeys(ids):
        time.sleep(0.25)
        t = get(b, f"{API}/threads/{tid}", {"format": "full"})
        msgs = t.get("messages", [])
        if not msgs:
            continue
        subj = b._headers(msgs[0]).get("subject", "")
        if any(s in subj.lower() for s in SKIP):
            continue
        rows = []
        for m in msgs:
            h = b._headers(m)
            rows.append({"from": h.get("from", ""), "to": h.get("to", ""), "date": h.get("date", ""),
                         "subject": h.get("subject", ""), "labels": m.get("labelIds", []),
                         "text": (strip_quote(text_of(m.get("payload", {}))) or m.get("snippet", ""))[:2000]})
        if not any(me not in r["from"].lower() for r in rows):
            continue
        out.append({"mailbox": label, "thread_id": tid, "subject": subj, "messages": rows})
    return out


if __name__ == "__main__":
    res = []
    for pre, label in (("ECHO_", "echo"), ("", "h2oh")):
        try:
            res += dump(box(pre), label)
        except Exception as e:
            res.append({"mailbox": label, "error": type(e).__name__ + ": " + str(e)[:400]})
    json.dump(res, open(sys.argv[1], "w"))
