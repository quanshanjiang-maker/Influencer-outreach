"""One-off, read-only: find PayPal invoice emails in the echo mailbox and pull the view/pay links from the HTML."""
import base64
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from inbox_scan import API, box, get  # noqa: E402


def html_of(part):
    if part.get("mimeType") == "text/html" and part.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(part["body"]["data"] + "==").decode("utf-8", "replace")
    for p in part.get("parts", []) or []:
        h = html_of(p)
        if h:
            return h
    return ""


b = box("ECHO_")
ids = [m["id"] for m in get(b, f"{API}/messages", {"q": "from:paypal.com", "includeSpamTrash": "true"}).get("messages", [])]
out = []
for mid in ids:
    m = get(b, f"{API}/messages/{mid}", {"format": "full"})
    h = b._headers(m)
    links = sorted(set(u for u in re.findall(r'href="([^"]+)"', html_of(m.get("payload", {})))
                       if "invoice" in u.lower() or "paypal.com/i" in u.lower()))
    out.append({"date": h.get("date"), "from": h.get("from"), "to": h.get("to"), "subject": h.get("subject"),
                "labels": m.get("labelIds", []), "links": links[:10]})
json.dump(out, open(sys.argv[1], "w"), indent=1)
