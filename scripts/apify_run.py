"""One-off: run a list of Apify actor calls, each with a hard cost cap, and save the rows."""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

H = {"Authorization": "Bearer " + os.environ.get("APIFY_TOKEN", "")}
B = "https://api.apify.com/v2/"


def run_actor(actor, inp, max_usd, timeout_s=900):
    """Start one actor run, wait for it and return (rows, info). Never retries a started run."""
    r = requests.post(B + "acts/" + actor.replace("/", "~") + "/runs", headers=H, json=inp,
                      params={"maxTotalChargeUsd": max_usd, "timeout": timeout_s}, timeout=60)
    if r.status_code >= 300:
        return [], {"actor": actor, "http": r.status_code, "error": r.text[:400]}
    d, t0 = r.json()["data"], time.time()
    while d["status"] in ("READY", "RUNNING", "TIMING-OUT", "ABORTING") and time.time() - t0 < timeout_s + 60:
        time.sleep(3)
        try:
            d = requests.get(B + "actor-runs/" + d["id"], headers=H, timeout=30).json()["data"]
        except (requests.RequestException, KeyError, ValueError):
            pass
    rows, off = [], 0
    while True:
        page = requests.get(B + f"datasets/{d['defaultDatasetId']}/items", headers=H,
                            params={"offset": off, "limit": 5000, "clean": 1}, timeout=120).json()
        rows += page
        off += len(page)
        if len(page) < 5000:
            break
    return rows, {"actor": actor, "status": d["status"], "message": (d.get("statusMessage") or "")[:300], "rows": len(rows),
                  "usd": d.get("usageTotalUsd"), "events": d.get("chargedEventCounts"), "seconds": round(time.time() - t0)}


def main(req_path, out_path):
    jobs = json.load(open(req_path))["jobs"]
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda j: run_actor(j["actor"], j["input"], j["max_usd"]), jobs))
    json.dump([{"job": j, "info": i, "rows": r} for j, (r, i) in zip(jobs, res)], open(out_path, "w"))
    for _, i in res:
        print(i.get("actor"), i.get("status"), i.get("rows"), i.get("usd"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
