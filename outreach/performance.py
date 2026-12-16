"""Post performance snapshots: X metrics into a Notion performance table.

Each row in the Creator Bank data source with a "帖子链接 Post link" is one creator
post. Every run refreshes the latest metrics (Post views / likes / reposts /
replies / quotes / bookmarks, Metrics updated) and, once a post is 24 h / 72 h / 7 days old, fills
"Views 24h" / "Views 72h" / "Views 7d" if they are still empty. Rows whose
"Views 7d" is already filled are left alone, so finished campaigns stop costing
API calls. Columns other than these are never touched.

Env: NOTION_TOKEN (internal integration shared with the database),
NOTION_PERF_DATA_SOURCE_ID, TWITTERAPI_IO_KEY.
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone

import requests

NOTION = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"
TWITTER = "https://api.twitterapi.io"
SLOTS = (("Views 24h", 24), ("Views 72h", 72), ("Views 7d", 168))
POST_LINK = "帖子链接 Post link"
UPDATED = "Metrics updated"
METRICS = {"Post views": "viewCount", "Post likes": "likeCount", "Post reposts": "retweetCount",
           "Post replies": "replyCount", "Post quotes": "quoteCount", "Post bookmarks": "bookmarkCount"}
STATUS_ID = re.compile(r"/status(?:es)?/(\d+)")


def tweet_id(url: str | None) -> str | None:
    m = STATUS_ID.search(url or "")
    return m.group(1) if m else None


def parse_x_time(s: str | None) -> datetime | None:
    if not s:
        return None
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def due_slots(age_hours: float, filled: dict[str, bool]) -> list[str]:
    """Snapshot columns that should be written now: old enough and still empty."""
    return [name for name, hours in SLOTS if age_hours >= hours and not filled.get(name)]


def build_update(row_props: dict, tweet: dict, now: datetime) -> dict:
    """Notion properties payload for one row."""
    props: dict = {}
    views = int(tweet.get("viewCount") or 0)
    for col, key in METRICS.items():
        props[col] = {"number": int(tweet.get(key) or 0)}
    props[UPDATED] = {"date": {"start": now.isoformat(timespec="seconds")}}
    posted = parse_x_time(tweet.get("createdAt"))
    if posted is None:
        start = ((row_props.get("Posted at") or {}).get("date") or {}).get("start")
        posted = parse_x_time(start)
    elif not ((row_props.get("Posted at") or {}).get("date")):
        props["Posted at"] = {"date": {"start": posted.isoformat()}}
    if posted is not None:
        age = (now - posted).total_seconds() / 3600
        filled = {name: (row_props.get(name) or {}).get("number") is not None for name, _ in SLOTS}
        for name in due_slots(age, filled):
            props[name] = {"number": views}
    return props


class Notion:
    def __init__(self, token: str):
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION,
                               "Content-Type": "application/json"})

    def open_rows(self, data_source_id: str) -> list[dict]:
        body = {"filter": {"and": [{"property": POST_LINK, "url": {"is_not_empty": True}},
                                   {"property": "Views 7d", "number": {"is_empty": True}}]},
                "page_size": 100}
        rows, cursor = [], None
        while True:
            if cursor:
                body["start_cursor"] = cursor
            r = self.s.post(f"{NOTION}/data_sources/{data_source_id}/query", json=body, timeout=30)
            r.raise_for_status()
            d = r.json()
            rows += d.get("results", [])
            if not d.get("has_more"):
                return rows
            cursor = d.get("next_cursor")

    def update(self, page_id: str, props: dict) -> None:
        r = self.s.patch(f"{NOTION}/pages/{page_id}", json={"properties": props}, timeout=30)
        r.raise_for_status()


def fetch_tweets(ids: list[str], api_key: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    s = requests.Session()
    s.headers["X-API-Key"] = api_key
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        for attempt in range(4):
            r = s.get(f"{TWITTER}/twitter/tweets", params={"tweet_ids": ",".join(chunk)}, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 ** attempt + 1)
                continue
            r.raise_for_status()
            for t in r.json().get("tweets") or []:
                out[str(t.get("id"))] = t
            break
    return out


def run(dry_run: bool = False, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    notion = Notion(os.environ["NOTION_TOKEN"])
    rows = notion.open_rows(os.environ["NOTION_PERF_DATA_SOURCE_ID"])
    by_id = {}
    for row in rows:
        tid = tweet_id((row["properties"].get(POST_LINK) or {}).get("url"))
        if tid:
            by_id[tid] = row
    tweets = fetch_tweets(list(by_id), os.environ["TWITTERAPI_IO_KEY"]) if by_id else {}
    updated = 0
    for tid, row in by_id.items():
        t = tweets.get(tid)
        if not t:
            print(f"skip {tid}: tweet not returned")
            continue
        props = build_update(row["properties"], t, now)
        slots = [k for k in props if k.startswith("Views ")]
        print(f"{tid}: views={props['Post views']['number']} snapshots={slots or '-'}")
        if not dry_run:
            notion.update(row["id"], props)
        updated += 1
    print(f"{updated} of {len(rows)} open rows {'would be ' if dry_run else ''}updated")
    return updated
