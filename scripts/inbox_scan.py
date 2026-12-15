"""One-off, read-only: list every incoming message since a date in the outreach mailboxes (inbox + spam).

Usage: python scripts/inbox_scan.py 2026/12/14 out.json
Covers echo@ and the creators@ account (partnerships@ is an alias there). Sends nothing.
"""
import json
import sys

import requests

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__file__), ".."))
from outreach.mail.gmail import API  # noqa: E402
from scripts.ads_replies import msg_info  # noqa: E402
from scripts.ads_send import make_box  # noqa: E402


def main(since: str, dst: str) -> None:
    out = {"messages": [], "errors": []}
    for name in ("echo", "creators"):
        try:
            box = make_box(name)
            token, ids = None, []
            while True:
                params = {"q": f"after:{since} -in:sent -in:chats", "includeSpamTrash": "true", "maxResults": 500}
                if token:
                    params["pageToken"] = token
                res = requests.get(f"{API}/messages", headers=box._auth(), timeout=30, params=params).json()
                ids += [m["id"] for m in res.get("messages", [])]
                token = res.get("nextPageToken")
                if not token:
                    break
            for i in ids:
                m = requests.get(f"{API}/messages/{i}", headers=box._auth(), timeout=30,
                                 params={"format": "full"}).json()
                files = []
                stack = [m.get("payload", {})]
                while stack:
                    part = stack.pop()
                    if part.get("filename"):
                        files.append(part["filename"])
                    stack += part.get("parts", []) or []
                out["messages"].append({"mailbox": name, **msg_info(m), "attachments": files})
        except Exception as e:
            out["errors"].append({"mailbox": name, "error": str(e)[:300]})
    json.dump(out, open(dst, "w"), indent=1)
    print(f"messages={len(out['messages'])} errors={len(out['errors'])}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
