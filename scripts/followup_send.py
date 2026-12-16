"""One-off: send approved follow-up replies in existing threads (approved by the user in chat, 2026-12-16).

Usage: python scripts/followup_send.py payload.json sent.json
payload.json: [{"handle", "to", "body", "mailbox": "echo"|"default", "thread_id"?, "bcc"?, "delay"?}]
Replies in the original thread with "Re: <original subject>". Without a thread_id, the latest sent
thread to that address in the same mailbox is used; if none is found the row is skipped, not sent.
"""
import json
import os
import random
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from outreach.mail.gmail import API, GmailMailbox  # noqa: E402


def make_box(key: str) -> GmailMailbox:
    e, pre = os.environ, ("ECHO_" if key == "echo" else "")
    return GmailMailbox(e[pre + "GMAIL_ADDRESS"].strip(), e.get("SENDER_NAME", "").strip(),
                        e.get(pre + "GOOGLE_CLIENT_ID") or e["GOOGLE_CLIENT_ID"],
                        e.get(pre + "GOOGLE_CLIENT_SECRET") or e["GOOGLE_CLIENT_SECRET"],
                        e[pre + "GOOGLE_REFRESH_TOKEN"])


def find_thread(box: GmailMailbox, to: str) -> str:
    r = requests.get(f"{API}/messages", headers=box._auth(), timeout=20,
                     params={"q": f"in:sent to:{to}", "maxResults": 5})
    r.raise_for_status()
    msgs = r.json().get("messages", [])
    return msgs[0]["threadId"] if msgs else ""


def main(src: str, dst: str) -> None:
    rows, boxes, out = json.load(open(src)), {}, []
    for i, r in enumerate(rows):
        try:
            box = boxes.setdefault(r["mailbox"], make_box(r["mailbox"]))
            tid = r.get("thread_id") or find_thread(box, r["to"])
            if not tid:
                raise RuntimeError("original thread not found; not sent")
            msgs = box._thread(tid).get("messages", [])
            subj = box._headers(msgs[0]).get("subject", "") if msgs else ""
            subj = subj if subj.lower().startswith("re:") else f"Re: {subj}"
            m = box.send(r["to"], subj, r["body"], thread_id=tid, bcc=r.get("bcc", ""))
            out.append({"handle": r["handle"], "to": r["to"], "from": box.address, "ok": True, "subject": subj,
                        "thread_id": m.thread_id, "message_id": m.message_id,
                        "sent_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            print(f"sent {i + 1}/{len(rows)}", flush=True)
        except Exception as e:  # keep going; report per row
            out.append({"handle": r["handle"], "to": r["to"], "ok": False, "error": str(e)[:300]})
            print(f"failed {i + 1}/{len(rows)}", flush=True)
        json.dump(out, open(dst, "w"), indent=1)
        if i < len(rows) - 1:
            lo, hi = r.get("delay", [60, 150])
            time.sleep(random.uniform(lo, hi))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
