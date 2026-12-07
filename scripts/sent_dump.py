"""One-off, read-only: list every first-touch email we sent since 11-20 (both mailboxes) with recipient, subject,
date and the start of the body, to count interview invitations. Sends nothing."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from inbox_scan import API, box, get, text_of  # noqa: E402


def dump(b, label):
    ids, token = [], None
    while True:
        p = {"q": "in:sent after:2026/11/20", "maxResults": 500}
        if token:
            p["pageToken"] = token
        j = get(b, f"{API}/messages", p)
        ids += [m["id"] for m in j.get("messages", [])]
        token = j.get("nextPageToken")
        if not token:
            break
    out = []
    for mid in ids:
        time.sleep(0.2)
        m = get(b, f"{API}/messages/{mid}", {"format": "full"})
        h = b._headers(m)
        out.append({"mailbox": label, "thread_id": m.get("threadId"), "to": h.get("to", ""), "bcc": h.get("bcc", ""),
                    "date": h.get("date", ""), "subject": h.get("subject", ""),
                    "text": text_of(m.get("payload", {}))[:1500]})
    return out


if __name__ == "__main__":
    res = []
    for pre, label in (("ECHO_", "echo"), ("", "h2oh")):
        try:
            res += dump(box(pre), label)
        except Exception as e:
            res.append({"mailbox": label, "error": type(e).__name__ + ": " + str(e)[:400]})
    json.dump(res, open(sys.argv[1], "w"))
