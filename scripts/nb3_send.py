"""One-off: send the approved Nano Banana 3 first emails (approved by the user in chat, 2026-12-22).

Usage: python scripts/ads_send.py payload.json sent.json
payload.json: [{"handle", "to", "subject", "body", "mailbox": echo|creators|partnerships, "thread_id"?, "delay": [lo, hi]}]
Sends one at a time with random human-like gaps, round-robin order fixed by the payload.
"""
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from outreach.mail.gmail import GmailMailbox  # noqa: E402

FROM_NAME = "Echo from Frevana"


def make_box(key: str) -> GmailMailbox:
    e = os.environ
    if key == "echo":
        return GmailMailbox(e["ECHO_GMAIL_ADDRESS"].strip(), FROM_NAME,
                            e.get("ECHO_GOOGLE_CLIENT_ID") or e["GOOGLE_CLIENT_ID"],
                            e.get("ECHO_GOOGLE_CLIENT_SECRET") or e["GOOGLE_CLIENT_SECRET"],
                            e["ECHO_GOOGLE_REFRESH_TOKEN"])
    if key not in ("creators", "partnerships"):
        raise ValueError(f"unknown mailbox {key!r}")
    address = e["CREATORS_GMAIL_ADDRESS"].strip() if key == "creators" else "partnerships@frevana.app"
    return GmailMailbox(address, FROM_NAME, e["CREATORS_GOOGLE_CLIENT_ID"], e["CREATORS_GOOGLE_CLIENT_SECRET"],
                        e["CREATORS_GOOGLE_REFRESH_TOKEN"])


def check_mailbox(row: dict) -> None:
    """Owner's rule (2026-12-23): echo@ may only reply in threads it started, never send a first email."""
    if row["mailbox"] == "echo" and not row.get("thread_id"):
        raise ValueError("echo@ may only reply in an existing thread")


def main(src: str, dst: str) -> None:
    rows = json.load(open(src))
    boxes, out = {}, []
    for i, r in enumerate(rows):
        try:
            check_mailbox(r)
            box = boxes.setdefault(r["mailbox"], make_box(r["mailbox"]))
            m = box.send(r["to"], r["subject"], r["body"], thread_id=r.get("thread_id", ""))
            out.append({"handle": r["handle"], "to": r["to"], "from": box.address, "ok": True,
                        "thread_id": m.thread_id, "message_id": m.message_id,
                        "sent_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            print(f"sent {i + 1}/{len(rows)}", flush=True)
        except Exception as e:  # keep going; report per row
            out.append({"handle": r["handle"], "to": r["to"], "from": r["mailbox"], "ok": False,
                        "error": str(e)[:300]})
            print(f"failed {i + 1}/{len(rows)}", flush=True)
        json.dump(out, open(dst, "w"), indent=1)
        if i < len(rows) - 1:
            lo, hi = r.get("delay", [60, 200])
            time.sleep(random.uniform(lo, hi))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
