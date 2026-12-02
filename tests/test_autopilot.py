from datetime import datetime, timedelta, timezone

from outreach import autopilot as A
from outreach import negotiate as N
from outreach.mail.base import Reply, SentMessage


def test_pick_top_n_with_email_for_criteria():
    rows = [(2, {"status": "ready", "criteria": "c1", "email": "a@x.com", "score": 8, "platform": "x"}),
            (3, {"status": "ready", "criteria": "c1", "email": "", "score": 9, "platform": "x"}),
            (4, {"status": "ready", "criteria": "c1", "email": "b@x.com", "score": 9.5, "platform": "x"}),
            (5, {"status": "ready", "criteria": "c2", "email": "c@x.com", "score": 10, "platform": "x"}),
            (6, {"status": "ready", "criteria": "c1", "email": "d@x.com", "score": 6, "platform": "x"})]
    got = A.pick(rows, "c1", "Camp", "default", 5)
    assert [n for n, _ in got] == [4, 2]
    assert got[0][1] == {"status": "approved", "campaign": "Camp", "template": "default"}


class FakeSheet:
    def __init__(self, rows):
        self.rows, self.updates, self.logged = rows, [], []

    def read_candidates(self):
        return self.rows

    def update_candidates(self, u):
        self.updates += u

    def append_outreach(self, r):
        self.logged += r


class FakeBox:
    address = "echo@frevana.com"

    def __init__(self, replies):
        self._replies, self.sent = replies, []

    def replies(self, thread):
        return self._replies

    def recent_from(self, senders, days=7):
        return []

    def send(self, to, subject, body, thread_id="", in_reply_to=""):
        self.sent.append(body)
        return SentMessage("<m>", thread_id)


def row(**kw):
    base = {"campaign": "Camp", "status": "sent", "username": "alice", "email": "a@x.com",
            "send_from": "echo@frevana.com", "thread_id": "t1", "followers": 60000, "avg_views": 10000,
            "sent_at": datetime.now(timezone.utc).isoformat()}
    base.update(kw)
    return base


def test_exposure_quote_gets_counter_email(monkeypatch):
    class C:
        category, summary = "pricing", "rates"
        price_post = price_thread = price_retweet = ""
        price_quote = "$200"
    monkeypatch.setattr(A, "classify_reply", lambda *a: C())
    box = FakeBox([Reply("bob", "d1", "my quote is $200")])
    sheet = FakeSheet([(2, row())])
    counts = A.run(sheet, {box.address: box}, None, "m", {"alice": N.EXPOSURE}, sleep=lambda s: None)
    assert counts == {"countered": 1}
    assert "$40" in box.sent[0]
    ch = sheet.updates[0][1]
    assert ch["our_offer"] == 40 and ch["max_offer"] == 50 and ch["seen_replies"] == 1


def test_broken_amount_is_never_sent(monkeypatch):
    monkeypatch.setattr(A, "BODIES", {**A.BODIES, "counter": "Hi {name}, could you do 0?"})
    class C:
        category, summary = "pricing", ""
        price_post = price_thread = price_retweet = ""
        price_quote = "$200"
    monkeypatch.setattr(A, "classify_reply", lambda *a: C())
    box = FakeBox([Reply("bob", "d1", "$200")])
    sheet = FakeSheet([(2, row())])
    A.run(sheet, {box.address: box}, None, "m", {"alice": N.EXPOSURE}, sleep=lambda s: None)
    assert box.sent == []
    assert sheet.updates[0][1]["status"] == "escalated"


def test_followup_after_3_days_then_no_reply():
    old = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
    box = FakeBox([])
    sheet = FakeSheet([(2, row(sent_at=old)), (3, row(sent_at=old, followup_count=1, username="bo"))])
    A.run(sheet, {box.address: box}, None, "m", {}, sleep=lambda s: None)
    assert dict(sheet.updates) == {2: {"status": "followup_approved"}, 3: {"status": "no_reply"}}


def test_notion_record_maps_status_and_flag():
    rec = A.notion_record(row(status="escalated", nego_note="粉丝很少但报价高", suggested_offer=30))
    assert rec["status"] == "Negotiating" and "建议 $30" in rec["flag"]
    assert A.notion_record(row(status="agreed", agreed_price=40))["status"] == "Locked"
