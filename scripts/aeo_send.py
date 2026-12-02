"""One-off: send the approved AEO Desk launch emails from the tool's Gmail mailbox.

Usage: python scripts/aeo_send.py payload.json sent.json
payload.json: [{"handle", "to", "subject", "body"}]; "{name}" in body becomes SENDER_NAME.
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
    box = GmailMailbox(os.environ["GMAIL_ADDRESS"].strip(), name, os.environ["GOOGLE_CLIENT_ID"],
                       os.environ["GOOGLE_CLIENT_SECRET"], os.environ["GOOGLE_REFRESH_TOKEN"])
    out = []
    for i, r in enumerate(rows):
        body = r["body"].replace("{name}", name or "The AEO Desk team")
        try:
            m = box.send(r["to"], r["subject"], body, thread_id=r.get("thread_id", ""))
            out.append({"handle": r["handle"], "to": r["to"], "ok": True,
                        "thread_id": m.thread_id, "message_id": m.message_id})
            print(f"sent {i + 1}/{len(rows)}")
        except Exception as e:  # keep going; report per row
            out.append({"handle": r["handle"], "to": r["to"], "ok": False, "error": str(e)[:300]})
            print(f"failed {i + 1}/{len(rows)}")
        json.dump(out, open(dst, "w"), indent=1)
        if i < len(rows) - 1:
            time.sleep(random.uniform(20, 40))
    json.dump({"from": box.address, "sender_name": name, "rows": out}, open(dst, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
