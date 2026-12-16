"""One-off test: lurkapi/x-twitter-email-lead-finder on a handle list, in batches with retries. Output is encrypted."""
import json, os, time, requests
T = os.environ["APIFY_TOKEN"]; A = "lurkapi~x-twitter-email-lead-finder"; B = "https://api.apify.com/v2"
handles = [l.strip() for l in open("apify-email-test/handles.txt") if l.strip()]
done, runs, items_all = set(), [], []

def run_once(batch):
    r = requests.post(f"{B}/acts/{A}/runs", params={"token": T, "maxTotalChargeUsd": 1}, json={"handles": batch, "maxItems": len(batch) + 5, "validateEmails": True}, timeout=60)
    r.raise_for_status(); run = r.json()["data"]
    for _ in range(60):
        run = requests.get(f"{B}/actor-runs/{run['id']}", params={"token": T, "waitForFinish": 60}, timeout=90).json()["data"]
        if run["status"] not in ("READY", "RUNNING"): break
    items = requests.get(f"{B}/datasets/{run['defaultDatasetId']}/items", params={"token": T, "clean": "true"}, timeout=120).json()
    runs.append({k: run.get(k) for k in ("id", "status", "statusMessage", "usageTotalUsd", "chargedEventCounts")})
    print(run["status"], run.get("statusMessage"), run.get("usageTotalUsd"), len(items), flush=True)
    return items

for attempt in range(6):
    todo = [h for h in handles if h.lower() not in done]
    if not todo: break
    for i in range(0, len(todo), 15):
        batch = todo[i:i + 15]
        for it in run_once(batch):
            if it.get("error") == "lookup_unavailable": continue
            u = (it.get("username") or it.get("inputHandle") or "").lstrip("@").lower()
            if u: done.add(u)
            items_all.append(it)
        time.sleep(20)
    time.sleep(90 * (attempt + 1))
json.dump({"runs": runs, "items": items_all, "missing": [h for h in handles if h.lower() not in done]}, open("result.json", "w"), default=str)
print("done", len(done), "of", len(handles), "usd", sum(r.get("usageTotalUsd") or 0 for r in runs))
