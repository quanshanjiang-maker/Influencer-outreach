"""One-off: send the approved AEO Desk e-commerce batch emails from the tool's Gmail mailbox.

Usage: python scripts/ecom_send.py payload.json sent.json
payload.json: [{"handle", "to", "subject", "body", "mailbox"?, "delay"?, "bcc"?}]; "{name}" in body becomes SENDER_NAME.
"""
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from outreach.mail.gmail import GmailMailbox  # noqa: E402


def main(src: str, dst: str) -> None:
    rows = json.load(open(src))
    name = os.environ.get("SENDER_NAME", "").strip()
    boxes = {}

    def mailbox(key: str) -> GmailMailbox:
        # "echo" uses the ECHO_* secrets (echo@frevana.com); anything else the default mailbox.
        if key not in boxes:
            pre = "ECHO_" if key == "echo" else ""
            boxes[key] = GmailMailbox(os.environ[pre + "GMAIL_ADDRESS"].strip(), name, (os.environ.get(pre + "GOOGLE_CLIENT_ID") or os.environ["GOOGLE_CLIENT_ID"]),
                                      (os.environ.get(pre + "GOOGLE_CLIENT_SECRET") or os.environ["GOOGLE_CLIENT_SECRET"]),
                               os.environ[pre + "GOOGLE_REFRESH_TOKEN"])
        return boxes[key]

    box = None
    out = []
    for i, r in enumerate(rows):
        body = r["body"].replace("{name}", name or "The AEO Desk team")
        try:
            box = mailbox(r.get("mailbox", ""))
            m = box.send(r["to"], r["subject"], body, thread_id=r.get("thread_id", ""), bcc=r.get("bcc", ""))
            out.append({"handle": r["handle"], "to": r["to"], "ok": True,
                        "thread_id": m.thread_id, "message_id": m.message_id})
            print(f"sent {i + 1}/{len(rows)}")
        except Exception as e:  # keep going; report per row
            out.append({"handle": r["handle"], "to": r["to"], "ok": False, "error": str(e)[:300]})
            print(f"failed {i + 1}/{len(rows)}")
        json.dump(out, open(dst, "w"), indent=1)
        if i < len(rows) - 1:
            lo, hi = r.get("delay", [20, 40])
            time.sleep(random.uniform(lo, hi))
    json.dump({"from": box.address if box else "", "sender_name": name, "rows": out}, open(dst, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
