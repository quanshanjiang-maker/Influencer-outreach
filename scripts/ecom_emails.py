"""One-off, round 3: email lookup for a fixed target list (given website + clean name), plus
fresh profile info (DM open, location). Input/output encrypted by the workflow.

Usage: python scripts/ecom_emails.py request.json out.json
request.json: {"targets": [{"handle", "website", "name"}]}
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import ecom_scan as E  # noqa: E402
import ecom_scan2 as R  # noqa: E402

URL = re.compile(r'"expanded_url"\s*:\s*"([^"]+)"')


def main(src, dst):
    req = json.load(open(src))
    out = []
    for t in req["targets"]:
        d = E.get("/twitter/user/info", {"userName": t["handle"]})
        data = d.get("data") or {}
        p = E.user_rec(data)
        urls = [u for u in URL.findall(json.dumps(data)) if not re.search(r"(t\.co|twitter\.com|x\.com)/", u)]
        p["urls_seen"] = urls[:5]
        p["website"] = t.get("website") or (urls[0] if urls else "")
        p["name"] = t.get("name") or p.get("name")
        p["handle"] = t["handle"]
        R.email_lookup(p)
        out.append(p)
    json.dump({"calls": E.CALLS, "hunter_used": R.hunter_used, "targets": out}, open(dst, "w"), ensure_ascii=False)
    print(f"done: {len(out)} targets, hunter {R.hunter_used}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
