"""Read-only check of a Gmail API mailbox: token works, which address it is, which send-as
addresses (aliases) Gmail allows. Sends nothing. Prints only addresses and statuses."""
import os
import sys

import requests

API = "https://gmail.googleapis.com/gmail/v1/users/me"
prefix = sys.argv[1] if len(sys.argv) > 1 else "CREATORS"
creds = {"client_id": os.getenv(f"{prefix}_GOOGLE_CLIENT_ID", "").strip(),
         "client_secret": os.getenv(f"{prefix}_GOOGLE_CLIENT_SECRET", "").strip(),
         "refresh_token": os.getenv(f"{prefix}_GOOGLE_REFRESH_TOKEN", "").strip(),
         "grant_type": "refresh_token"}
lines = [f"mailbox check ({prefix})",
         "secrets present: " + ", ".join(f"{k}={'yes' if v else 'NO'}" for k, v in creds.items() if k != "grant_type")]
r = requests.post("https://oauth2.googleapis.com/token", data=creds, timeout=20)
if not r.ok:
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    lines.append(f"token refresh: FAILED {r.status_code} {j.get('error', '')} {j.get('error_description', '')}")
else:
    d = r.json()
    lines.append("token refresh: ok; scopes: " + d.get("scope", ""))
    h = {"Authorization": f"Bearer {d['access_token']}"}
    p = requests.get(f"{API}/profile", headers=h, timeout=20)
    lines.append(f"profile: {p.status_code} {p.json().get('emailAddress', '') if p.ok else p.text[:200]}")
    s = requests.get(f"{API}/settings/sendAs", headers=h, timeout=20)
    if s.ok:
        for a in s.json().get("sendAs", []):
            lines.append(f"send-as: {a.get('sendAsEmail')} default={a.get('isDefault', False)} "
                         f"status={a.get('verificationStatus', 'n/a')} name={a.get('displayName', '')!r}")
    else:
        lines.append(f"send-as list: {s.status_code} {s.text[:200]}")
    lb = requests.get(f"{API}/labels/INBOX", headers=h, timeout=20)
    if lb.ok:
        lines.append(f"inbox messages total: {lb.json().get('messagesTotal')}")
print("\n".join(lines))
os.makedirs("checks", exist_ok=True)
with open(f"checks/mailbox-{prefix.lower()}.txt", "w") as f:
    f.write("\n".join(lines) + "\n")
