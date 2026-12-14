"""One-off, read-only: collect replies/bounces to the ChatGPT Ads first emails (sent 2026-12-14).

Usage: python scripts/ads_replies.py threads.json out.json
threads.json: [{"handle", "to", "from", "thread_id"}]. Reads each thread plus any mail since the send
(inbox and spam) from the creators' addresses or bounce senders. Sends nothing.
"""
import base64
import json
import os
import sys

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from outreach.mail.gmail import API  # noqa: E402
from scripts.ads_send import make_box  # noqa: E402


def body_text(payload: dict) -> str:
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", "replace")
    for p in payload.get("parts", []) or []:
        t = body_text(p)
        if t:
            return t
    return ""


def msg_info(m: dict) -> dict:
    h = {x["name"].lower(): x["value"] for x in m.get("payload", {}).get("headers", [])}
    return {"id": m["id"], "thread_id": m.get("threadId"), "from": h.get("from", ""), "to": h.get("to", ""),
            "subject": h.get("subject", ""), "date": h.get("date", ""), "labels": m.get("labelIds", []),
            "text": (body_text(m.get("payload", {})) or m.get("snippet", ""))[:4000]}


def main(src: str, dst: str) -> None:
    rows = json.load(open(src))
    out = {"threads": [], "other": [], "errors": []}
    boxes = {"echo": make_box("echo"), "creators": make_box("creators")}
    seen = set()
    for r in rows:
        box = boxes["echo"] if r["from"].startswith("echo@") else boxes["creators"]
        try:
            t = requests.get(f"{API}/threads/{r['thread_id']}", headers=box._auth(), timeout=30,
                             params={"format": "full"}).json()
            msgs = [msg_info(m) for m in t.get("messages", [])]
            for m in msgs:
                seen.add(m["id"])
            out["threads"].append({**r, "messages": [m for m in msgs if "SENT" not in m["labels"]]})
        except Exception as e:
            out["errors"].append({"handle": r["handle"], "error": str(e)[:300]})
    addrs = {r["to"].lower() for r in rows}
    q = "after:2026/12/14 -in:sent (from:mailer-daemon OR from:postmaster OR " + \
        " OR ".join(f"from:{a}" for a in sorted(addrs)) + ")"
    for name, box in boxes.items():
        try:
            res = requests.get(f"{API}/messages", headers=box._auth(), timeout=30,
                               params={"q": q, "includeSpamTrash": "true", "maxResults": 200}).json()
            for ref in res.get("messages", []):
                if ref["id"] in seen:
                    continue
                seen.add(ref["id"])
                m = requests.get(f"{API}/messages/{ref['id']}", headers=box._auth(), timeout=30,
                                 params={"format": "full"}).json()
                out["other"].append({"mailbox": name, **msg_info(m)})
        except Exception as e:
            out["errors"].append({"mailbox": name, "error": str(e)[:300]})
    json.dump(out, open(dst, "w"), indent=1)
    print(f"threads={len(out['threads'])} other={len(out['other'])} errors={len(out['errors'])}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
