"""One-off test: lurkapi/x-twitter-email-lead-finder on a handle list. Output is encrypted."""
import json, os, sys, time, requests
T = os.environ["APIFY_TOKEN"]; A = "lurkapi~x-twitter-email-lead-finder"; B = "https://api.apify.com/v2"
handles = [l.strip() for l in open("apify-email-test/handles.txt") if l.strip()]
inp = {"handles": handles, "maxItems": len(handles) + 10, "validateEmails": True}
r = requests.post(f"{B}/acts/{A}/runs", params={"token": T, "maxTotalChargeUsd": 2}, json=inp, timeout=60)
print("start", r.status_code); r.raise_for_status(); run = r.json()["data"]
for _ in range(120):
    run = requests.get(f"{B}/actor-runs/{run['id']}", params={"token": T, "waitForFinish": 60}, timeout=90).json()["data"]
    print(run["status"]); 
    if run["status"] not in ("READY", "RUNNING"): break
items = requests.get(f"{B}/datasets/{run['defaultDatasetId']}/items", params={"token": T, "clean": "true"}, timeout=120).json()
log = requests.get(f"{B}/logs/{run['id']}", params={"token": T}, timeout=60).text
keep = {k: run.get(k) for k in ("id", "status", "statusMessage", "usageTotalUsd", "chargedEventCounts", "pricingInfo", "stats", "startedAt", "finishedAt")}
json.dump({"run": keep, "items": items, "log_tail": log[-15000:]}, open("result.json", "w"), default=str)
print("items", len(items), "usd", run.get("usageTotalUsd"), run.get("chargedEventCounts"))
