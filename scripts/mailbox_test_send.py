"""Send deliverability test emails from creators@ and its alias partnerships@ (same OAuth token).
Usage: python scripts/mailbox_test_send.py ADDR1=TO1 ADDR2=TO2 ...  Recipients are only test inboxes."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from outreach.mail.gmail import GmailMailbox  # noqa: E402

NAME = "Echo from Frevana"
SUBJECT = "Quick question about a creator collab"
BODY = """Hey there, I'm Echo from Frevana!

We're working with a small group of creators on an upcoming product launch, and your content looks like a great fit for our audience.

Would you be open to a short paid collaboration? Happy to share details and hear your usual rate.

Thanks,
Echo
"""
lines = []
for pair in sys.argv[1:]:
    sender, to = pair.split("=", 1)
    box = GmailMailbox(sender, NAME, os.environ["CREATORS_GOOGLE_CLIENT_ID"],
                       os.environ["CREATORS_GOOGLE_CLIENT_SECRET"], os.environ["CREATORS_GOOGLE_REFRESH_TOKEN"])
    try:
        sent = box.send(to, SUBJECT, BODY)
        lines.append(f"sent {sender} -> {to}: ok thread={sent.thread_id}")
    except Exception as e:  # report and keep going
        lines.append(f"sent {sender} -> {to}: FAILED {e}")
print("\n".join(lines))
os.makedirs("checks", exist_ok=True)
with open("checks/test-send.txt", "w") as f:
    f.write("\n".join(lines) + "\n")
