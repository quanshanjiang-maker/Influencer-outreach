"""One-off: send one realistic outreach email from each mailbox to a mail-tester.com test address.

Only mail-tester addresses are allowed as recipients, so this can never reach a creator.
Usage: python scripts/deliverability_test.py H2OH_TEST_ADDR ECHO_TEST_ADDR
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from outreach.mail.gmail import GmailMailbox  # noqa: E402

SUBJECT = "Quote post for my AEO Desk launch today?"
BODY = """Hey Jordan, I'm Amy from Frevana! I liked your post on AI search changing how small brands get discovered.

I'm launching AEO Desk, an AI agent that gets e-commerce brands cited in ChatGPT, Perplexity, Gemini and other AI search engines. It's a game-changer for AI visibility: https://www.frevana.com/

The launch tweet comes with a fun offer: we'll match every dollar people spent on Profound or any AEO tool in 2026 with Frevana credits, 1:1, up to $500 per person.

I'd love it if you could quote my launch tweet. What's your rate?

Thanks,
Amy
"""


def box(pre: str) -> GmailMailbox:
    env = os.environ
    return GmailMailbox(env[pre + "GMAIL_ADDRESS"].strip(), env.get("SENDER_NAME", "Amy").strip() or "Amy",
                        env.get(pre + "GOOGLE_CLIENT_ID") or env["GOOGLE_CLIENT_ID"],
                        env.get(pre + "GOOGLE_CLIENT_SECRET") or env["GOOGLE_CLIENT_SECRET"],
                        env[pre + "GOOGLE_REFRESH_TOKEN"])


def main(h2oh_to: str, echo_to: str) -> None:
    for to in (h2oh_to, echo_to):
        if not re.fullmatch(r"test-[a-z0-9]+@srv1\.mail-tester\.com", to):
            raise SystemExit(f"refusing non mail-tester recipient: {to}")
    for label, pre, to in (("h2oh", "", h2oh_to), ("echo", "ECHO_", echo_to)):
        m = box(pre)
        sent = m.send(to, SUBJECT, BODY)
        print(f"{label}: sent from {m.address} to {to} (message {sent.message_id})")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
