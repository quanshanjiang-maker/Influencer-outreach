"""Read-only: list every incoming message since a date in the outreach mailboxes (inbox + spam + trash).

Usage: python scripts/inbox_scan.py 2026/12/21 out.json
Covers echo@ (read only, never send from it), the creators@ account (partnerships@ is an alias there)
and the default GMAIL_ADDRESS mailbox. Sends nothing.
"""
import base64
import html
import json
import os
import re
import sys

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from outreach.mail.gmail import API, GmailMailbox  # noqa: E402


def make_box(key: str) -> GmailMailbox:
    e = os.environ
    prefix = {"echo": "ECHO_", "creators": "CREATORS_", "default": ""}[key]
    return GmailMailbox(e[f"{prefix}GMAIL_ADDRESS"].strip(), "",
                        e.get(f"{prefix}GOOGLE_CLIENT_ID") or e["GOOGLE_CLIENT_ID"],
                        e.get(f"{prefix}GOOGLE_CLIENT_SECRET") or e["GOOGLE_CLIENT_SECRET"],
                        e[f"{prefix}GOOGLE_REFRESH_TOKEN"])


def part_text(payload: dict, mime: str) -> str:
    data = payload.get("body", {}).get("data")
    if payload.get("mimeType") == mime and data:
        return base64.urlsafe_b64decode(data).decode("utf-8", "replace")
    for p in payload.get("parts", []) or []:
        t = part_text(p, mime)
        if t:
            return t
    return ""


def body_text(payload: dict) -> str:
    plain = part_text(payload, "text/plain")
    if plain.strip():
        return plain
    markup = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", part_text(payload, "text/html"))
    markup = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li)>", "\n", markup)
    return html.unescape(re.sub(r"<[^>]+>", " ", markup)).strip()


def attachments(payload: dict) -> list[str]:
    names = [payload["filename"]] if payload.get("filename") else []
    for p in payload.get("parts", []) or []:
        names += attachments(p)
    return names


def msg_info(m: dict) -> dict:
    payload = m.get("payload", {})
    h = {x["name"].lower(): x["value"] for x in payload.get("headers", [])}
    return {"id": m["id"], "thread_id": m.get("threadId"), "from": h.get("from", ""), "to": h.get("to", ""),
            "subject": h.get("subject", ""), "date": h.get("date", ""), "labels": m.get("labelIds", []),
            "text": (body_text(payload) or m.get("snippet", ""))[:6000], "attachments": attachments(payload)}


def get(box: GmailMailbox, path: str, params: dict) -> dict:
    r = requests.get(f"{API}/{path}", headers=box._auth(), timeout=30, params=params)
    r.raise_for_status()
    return r.json()


def main(since: str, dst: str) -> None:
    out = {"addresses": {}, "messages": [], "errors": []}
    for name in ("echo", "creators", "default"):
        try:
            box = make_box(name)
            out["addresses"][name] = box.address
            token, ids = None, []
            while True:
                params = {"q": f"after:{since} -in:sent -in:chats", "includeSpamTrash": "true", "maxResults": 500}
                if token:
                    params["pageToken"] = token
                res = get(box, "messages", params)
                ids += [m["id"] for m in res.get("messages", [])]
                token = res.get("nextPageToken")
                if not token:
                    break
            for i in ids:
                out["messages"].append({"mailbox": name, **msg_info(get(box, f"messages/{i}", {"format": "full"}))})
        except Exception as e:
            out["errors"].append({"mailbox": name, "error": str(e)[:300]})
    json.dump(out, open(dst, "w"), indent=1)
    print(f"messages={len(out['messages'])} errors={len(out['errors'])}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
