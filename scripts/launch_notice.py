"""One-off (approved in chat 2026-12-04): reply in each partner's existing email thread with a launch-time notice.

Usage: python scripts/launch_notice.py payload.json result.json
payload.json: [{"handle", "to", "body"}]. "{name}" in body becomes SENDER_NAME.
For each row it searches both mailboxes (default + ECHO_*) for the newest thread with that address,
and replies in that thread from that mailbox. A row with no existing thread is skipped, never sent fresh.
"""
import base64
import json
import os
import sys
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import requests

API = "https://gmail.googleapis.com/gmail/v1/users/me"


class Box:
    def __init__(self, pre: str):
        self.address = os.environ[pre + "GMAIL_ADDRESS"].strip()
        self.creds = {"client_id": (os.environ.get(pre + "GOOGLE_CLIENT_ID") or os.environ["GOOGLE_CLIENT_ID"]).strip(),
                      "client_secret": (os.environ.get(pre + "GOOGLE_CLIENT_SECRET") or os.environ["GOOGLE_CLIENT_SECRET"]).strip(),
                      "refresh_token": os.environ[pre + "GOOGLE_REFRESH_TOKEN"].strip(), "grant_type": "refresh_token"}
        r = requests.post("https://oauth2.googleapis.com/token", data=self.creds, timeout=20)
        r.raise_for_status()
        self.h = {"Authorization": "Bearer " + r.json()["access_token"]}

    def get(self, path, **params):
        for attempt in range(4):
            r = requests.get(API + path, headers=self.h, params=params, timeout=30)
            if r.status_code in (403, 429) and "ateLimit" in r.text:
                time.sleep(15 * (attempt + 1))
                continue
            if not r.ok:
                raise RuntimeError(f"{r.status_code} {path}: {r.text[:200]}")
            return r.json()
        raise RuntimeError(f"{r.status_code} {path}: {r.text[:200]}")

    def newest_thread(self, addr: str):
        q = f"(to:{addr} OR from:{addr} OR cc:{addr}) newer_than:14d"
        msgs = self.get("/messages", q=q, maxResults=10, includeSpamTrash="true").get("messages", [])
        best = None
        for m in msgs:
            d = self.get(f"/messages/{m['id']}", format="metadata", metadataHeaders=["From"])
            frm = hdrs(d).get("from", "").lower()
            # Skip Bcc copies of mail the other mailbox sent: the thread must be this mailbox's or the creator's.
            if self.address.lower() not in frm and addr.lower() not in frm:
                continue
            if best is None or int(d["internalDate"]) > best[0]:
                best = (int(d["internalDate"]), d["threadId"])
        return best


def hdrs(m):
    return {x["name"].lower(): x["value"] for x in m.get("payload", {}).get("headers", [])}


def main(src, dst):
    rows = json.load(open(src))
    name = os.environ.get("SENDER_NAME", "").strip()
    boxes = {"default": Box(""), "echo": Box("ECHO_")}
    out = []
    for r in rows:
        res = {"handle": r["handle"], "to": r["to"], "ok": False}
        try:
            found = [(b.newest_thread(r["to"]), k) for k, b in boxes.items() if not r.get("mailbox") or r["mailbox"] == k]
            found = [(f, k) for f, k in found if f]
            if not found:
                res["error"] = "no existing thread in either mailbox; skipped"
                out.append(res)
                continue
            (ts, tid), key = max(found)
            box = boxes[key]
            t = box.get(f"/threads/{tid}", format="metadata",
                        metadataHeaders=["From", "To", "Subject", "Date", "Message-ID", "References"])
            ms = t.get("messages", [])
            first, last = hdrs(ms[0]), hdrs(ms[-1])
            subj = first.get("subject", "")
            if not subj.lower().startswith("re:"):
                subj = "Re: " + subj
            refs = (last.get("references", "") + " " + last.get("message-id", "")).strip()
            msg = EmailMessage()
            msg["From"] = formataddr((name, box.address)) if name else box.address
            msg["To"] = r["to"]
            msg["Subject"] = subj
            msg["Message-ID"] = make_msgid(domain=box.address.split("@")[-1])
            if last.get("message-id"):
                msg["In-Reply-To"] = last["message-id"]
                msg["References"] = refs
            msg.set_content(r["body"].replace("{name}", name or "Amy"))
            res.update({"mailbox": box.address, "subject": subj, "thread_messages": len(ms),
                        "thread_last_from": last.get("from", ""), "thread_last_date": last.get("date", "")})
            s = requests.post(API + "/messages/send", headers=box.h, timeout=30,
                              json={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode(), "threadId": tid})
            s.raise_for_status()
            res.update({"ok": True, "thread_id": s.json()["threadId"]})
        except Exception as e:  # report per row, keep going
            res["error"] = str(e)[:300]
        out.append(res)
        json.dump(out, open(dst, "w"), indent=1)
        time.sleep(8)
    json.dump({"sender_name": name, "rows": out}, open(dst, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
