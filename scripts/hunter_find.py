"""One-off, read-only: Hunter Email Finder / Domain Search for a list of creators (free plan, capped)."""
import json
import os
import sys

import requests

API = "https://api.hunter.io/v2/"


def main(req_path, out_path):
    req = json.load(open(req_path))
    key = os.environ.get("HUNTER_API_KEY")
    out = {"_meta": {"key_set": bool(key), "calls": 0, "errors": []}, "rows": {}}
    if not key:
        json.dump(out, open(out_path, "w"), indent=1)
        return
    try:
        out["_meta"]["account_before"] = requests.get(API + "account", params={"api_key": key}, timeout=20).json().get("data", {}).get("requests")
    except Exception as e:  # noqa: BLE001
        out["_meta"]["errors"].append(f"account: {e}")
    for r in req["rows"]:
        if out["_meta"]["calls"] >= req["max_calls"]:
            break
        parts = r["name"].split()
        if r["mode"] == "finder" and len(parts) >= 2:
            params = {"domain": r["domain"], "first_name": parts[0], "last_name": parts[-1], "api_key": key}
            url = API + "email-finder"
        else:
            params = {"domain": r["domain"], "limit": 10, "api_key": key}
            url = API + "domain-search"
        out["_meta"]["calls"] += 1
        try:
            resp = requests.get(url, params=params, timeout=30)
            body = resp.json()
        except Exception as e:  # noqa: BLE001
            out["_meta"]["errors"].append(f"{r['handle']}: {e}")
            continue
        if resp.status_code != 200:
            out["_meta"]["errors"].append(f"{r['handle']}: HTTP {resp.status_code} {json.dumps(body.get('errors'))[:200]}")
            if resp.status_code in (401, 403, 429):
                break
            continue
        d = body.get("data") or {}
        if url.endswith("email-finder"):
            res = [{"email": d.get("email"), "score": d.get("score"), "position": d.get("position"),
                    "status": (d.get("verification") or {}).get("status")}] if d.get("email") else []
        else:
            res = [{"email": e.get("value"), "score": e.get("confidence"),
                    "name": f"{e.get('first_name') or ''} {e.get('last_name') or ''}".strip(),
                    "position": e.get("position"), "type": e.get("type"),
                    "status": (e.get("verification") or {}).get("status")} for e in d.get("emails") or []]
        out["rows"][r["handle"]] = {"domain": r["domain"], "mode": r["mode"], "results": res}
    try:
        out["_meta"]["account_after"] = requests.get(API + "account", params={"api_key": key}, timeout=20).json().get("data", {}).get("requests")
    except Exception as e:  # noqa: BLE001
        out["_meta"]["errors"].append(f"account: {e}")
    json.dump(out, open(out_path, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
