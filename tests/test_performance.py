from datetime import datetime, timedelta, timezone

from outreach.performance import build_update, due_slots, tweet_id

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def x_time(dt):
    return dt.strftime("%a %b %d %H:%M:%S %z %Y")


def test_tweet_id():
    assert tweet_id("https://x.com/a/status/123?s=20") == "123"
    assert tweet_id("https://twitter.com/a/statuses/9") == "9"
    assert tweet_id("https://x.com/a") is None
    assert tweet_id(None) is None


def test_due_slots():
    assert due_slots(10, {}) == []
    assert due_slots(30, {}) == ["Views 24h"]
    assert due_slots(80, {"Views 24h": True}) == ["Views 72h"]
    assert due_slots(200, {}) == ["Views 24h", "Views 72h", "Views 7d"]


def test_build_update_fills_due_snapshot_and_posted_at():
    tweet = {"viewCount": 500, "likeCount": 7, "createdAt": x_time(NOW - timedelta(hours=30))}
    props = build_update({"Views 24h": {"number": None}}, tweet, NOW)
    assert props["Post views"] == {"number": 500}
    assert props["Post likes"] == {"number": 7}
    assert props["Post reposts"] == {"number": 0}
    assert props["Views 24h"] == {"number": 500}
    assert "Views 72h" not in props
    assert "Posted at" in props


def test_build_update_keeps_existing_snapshot_and_posted_at():
    tweet = {"viewCount": 900, "createdAt": x_time(NOW - timedelta(hours=100))}
    row = {"Views 24h": {"number": 300}, "Posted at": {"date": {"start": "2026-11-27"}}}
    props = build_update(row, tweet, NOW)
    assert "Views 24h" not in props
    assert props["Views 72h"] == {"number": 900}
    assert "Posted at" not in props
