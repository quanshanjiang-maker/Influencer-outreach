"""Mirror X creators from the Candidates sheet into Notion's Creator Bank (one row per creator).

Rules agreed with the user (2026-12-02):
* One table: every creator lives in Creator Bank (the "All Creators" view); the Campaign column says
  which campaigns they're in. A creator already in the table gets the new campaign added to their row,
  never a second row.
* The user's edits always win. Most columns are only filled while empty. Outreach status only moves
  forward and is never touched once the user set Confirmed / Dropped / Blocked. 角色 (role) is only
  filled while empty, and the user's choice there is what negotiation uses.
* Only X creators go to Notion (TikTok / Instagram stay in the sheet).
* Flags written by the tool start with FLAG_MARK; a flag the user wrote is never overwritten.

Env: NOTION_TOKEN (integration shared with Creator Bank), optional NOTION_CREATOR_DATA_SOURCE_ID.
"""
from __future__ import annotations

import os
import re
import time

import requests

NOTION = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"
DEFAULT_DATA_SOURCE = "4220b3a1-b6a1-812e-9bc3-000bfdae3146"  # Creator Bank (X-Black Friday Influencer)

FLAG_MARK = "【邮件】🤖 "
ROLE = "角色"
STATUS = "Outreach status"
# Our pipeline statuses, in order. "No reply" can still move on to Negotiating if they answer late.
STATUS_RANK = {"Not contacted": 0, "Contacted": 1, "No reply": 2, "Negotiating": 3, "Locked": 4, "Confirmed": 5}
USER_ONLY = {"Confirmed", "Dropped", "Blocked"}  # once set, the tool never changes the status


def handle_key(text: str | None) -> str:
    """'@Foo', 'foo', 'https://x.com/Foo' -> 'foo'."""
    s = (text or "").strip().lower()
    m = re.search(r"(?:x|twitter)\.com/([a-z0-9_]{1,15})", s)
    if m:
        return m.group(1)
    return s.lstrip("@").split()[0] if s else ""


# --- reading Notion property values ------------------------------------------
def _text(p: dict | None) -> str:
    if not p:
        return ""
    t = p.get("type")
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in p.get(t) or [])
    if t == "url":
        return p.get("url") or ""
    if t == "select":
        return (p.get("select") or {}).get("name", "")
    if t == "number":
        return "" if p.get("number") is None else str(p["number"])
    if t == "checkbox":
        return "true" if p.get("checkbox") else ""
    if t == "multi_select":
        return ",".join(o.get("name", "") for o in p.get("multi_select") or [])
    return ""


def _multi(p: dict | None) -> list[str]:
    return [o.get("name", "") for o in (p or {}).get("multi_select") or []]


def _rt(s: str) -> dict:
    return {"rich_text": [{"type": "text", "text": {"content": s[:1900]}}]}


# --- what to write -----------------------------------------------------------
def plan_update(existing: dict | None, rec: dict) -> dict:
    """Notion properties to write for one creator. `existing` is the current page's properties
    (None for a new row). `rec` keys: handle, profile_url, followers, median_views, country, campaign,
    role, quote, agreed_price, status, flag, score. Empty values in rec are ignored."""
    ex = existing or {}
    new = existing is None
    props: dict = {}

    def empty(name: str) -> bool:
        return new or not _text(ex.get(name)).strip()

    if new:
        props["Handle"] = {"title": [{"type": "text", "text": {"content": rec["handle"].lstrip("@")}}]}
    if rec.get("profile_url") and empty("Profile URL"):
        props["Profile URL"] = {"url": rec["profile_url"]}
    for col, key in (("Followers (k)", "followers"), ("Median normal views (k)", "median_views")):
        v = rec.get(key)
        if v and empty(col):
            props[col] = {"number": round(float(v) / 1000, 1)}
    if rec.get("score") not in (None, "") and empty("Score"):
        try:
            props["Score"] = {"number": float(rec["score"])}
        except ValueError:
            pass
    if rec.get("country") and empty("Country"):
        props["Country"] = _rt(rec["country"])
    if rec.get("role") and empty(ROLE):
        props[ROLE] = {"select": {"name": rec["role"]}}
    if rec.get("quote") and empty("Quote ($)"):
        props["Quote ($)"] = _rt(rec["quote"])
    if rec.get("campaign"):
        have = _multi(ex.get("Campaign"))
        if rec["campaign"] not in have:
            props["Campaign"] = {"multi_select": [{"name": n} for n in have + [rec["campaign"]]]}

    cur = _text(ex.get(STATUS))
    want = rec.get("status") or ""
    if want and cur not in USER_ONLY:
        if want == "Dropped":
            ok = STATUS_RANK.get(cur, 0) <= STATUS_RANK["Negotiating"]
        else:
            ok = want in STATUS_RANK and STATUS_RANK[want] > STATUS_RANK.get(cur, -1)
        if ok:
            props[STATUS] = {"select": {"name": want}}
            if want == "Locked":  # price agreed: waits in the Final Partners view for the user's approval
                if rec.get("agreed_price") and empty("砍价价格 Negotiated ($)"):
                    props["砍价价格 Negotiated ($)"] = _rt(f"Quote ${int(rec['agreed_price'])}")
                if rec.get("agreed_price") and empty("Final price ($)"):
                    props["Final price ($)"] = {"number": int(rec["agreed_price"])}
                if empty("Deal type"):
                    props["Deal type"] = {"select": {"name": "Quote"}}
                if empty("合作类型"):
                    props["合作类型"] = {"select": {"name": "备选 Backup"}}
                if not (ex.get("Backup 备选") or {}).get("checkbox"):
                    props["Backup 备选"] = {"checkbox": True}

    cur_flag = _text(ex.get("Flags"))
    flag = rec.get("flag")
    if flag is not None and (not cur_flag or cur_flag.startswith(FLAG_MARK)):
        value = (FLAG_MARK + flag) if flag else ""
        if value != cur_flag:
            props["Flags"] = _rt(value)
    return props


class Notion:
    def __init__(self, token: str, data_source_id: str | None = None):
        self.ds = data_source_id or os.getenv("NOTION_CREATOR_DATA_SOURCE_ID") or DEFAULT_DATA_SOURCE
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION,
                               "Content-Type": "application/json"})

    def _call(self, method: str, url: str, **kw) -> dict:
        for attempt in range(5):
            r = self.s.request(method, url, timeout=30, **kw)
            if r.status_code in (429, 502, 503, 504):
                time.sleep(float(r.headers.get("Retry-After", 2 ** attempt)))
                continue
            r.raise_for_status()
            return r.json()
        r.raise_for_status()
        return {}

    def rows(self) -> list[dict]:
        out, body = [], {"page_size": 100}
        while True:
            d = self._call("POST", f"{NOTION}/data_sources/{self.ds}/query", json=body)
            out += d.get("results", [])
            if not d.get("has_more"):
                return out
            body["start_cursor"] = d.get("next_cursor")

    def index(self) -> dict[str, dict]:
        """handle -> page, matched on Handle and on the X profile URL."""
        idx: dict[str, dict] = {}
        for page in self.rows():
            p = page.get("properties", {})
            for k in (handle_key(_text(p.get("Handle"))), handle_key(_text(p.get("Profile URL")))):
                if k and k not in idx:
                    idx[k] = page
        return idx

    def create(self, props: dict) -> dict:
        return self._call("POST", f"{NOTION}/pages",
                          json={"parent": {"type": "data_source_id", "data_source_id": self.ds}, "properties": props})

    def update(self, page_id: str, props: dict) -> None:
        self._call("PATCH", f"{NOTION}/pages/{page_id}", json={"properties": props})


def page_role(page: dict | None) -> str:
    return _text((page or {}).get("properties", {}).get(ROLE))


def page_status(page: dict | None) -> str:
    return _text((page or {}).get("properties", {}).get(STATUS))
