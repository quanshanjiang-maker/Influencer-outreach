"""Negotiation rules for X creator quotes (agreed with the user on 2026-12-02).

Pure functions only: no email, no sheet, no Notion. `decide()` turns a creator's quote into
one of four actions:

    accept    reply that the price works (the creator then waits for the user's roster approval)
    counter   reply with a lower offer (one round only)
    decline   politely pass (no need to ask the user)
    escalate  do nothing automatically; the user decides (a suggestion is attached)

Rules
-----
* Hard cap: never offer or accept more than $250 for one creator.
* Value by median recent views, never by follower count.
* Exposure accounts (曝光, not a real-looking person): worth at most CPM $5 on median views.
  Counter at ~80% of that (rounded down to $5), max = CPM $5. Above max after one counter: decline.
  e.g. 60K followers, ~10K median views, quote $200 -> counter $40, max $50.
* Real-audience creators (真人转化): their audience is real, so a higher CPM is fine.
  - quote within the cap: counter at half (1/3 if the quote is over $500); accept their next
    price if it is within the cap and CPM <= REAL_MAX_CPM, otherwise escalate.
  - quote over the cap: escalate with a suggestion of CPM $10 (counter) to $13 (max) on
    median views, e.g. 4K followers, ~15K median views, quote $500 -> suggest $150, max $200.
  - very few followers with a high quote (e.g. 1K followers asking $250): escalate,
    suggesting "ask if $30 works".
* Anything we can't judge (no price, no views, unknown role): escalate.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

CAP = 250                 # max $ for one creator, any role
EXPOSURE_MAX_CPM = 5.0    # 曝光: max $ per 1,000 median views
EXPOSURE_COUNTER_SHARE = 0.8
REAL_COUNTER_CPM = 10.0   # 真人转化 over the cap: suggested counter ...
REAL_MAX_CPM = 13.0       # ... and suggested max, per 1,000 median views
REAL_ACCEPT_MAX_CPM = 20.0  # 真人转化 within the cap: accept their 2nd price up to this CPM
TINY_FOLLOWERS = 2000     # "very few followers"
TINY_HIGH_QUOTE = 100     # ... quoting at least this much
TINY_SUGGESTION = 30
EXPENSIVE = 500           # quotes above this are countered at 1/3 instead of 1/2
MIN_OFFER = 10            # never counter below this; decline instead

EXPOSURE, REAL = "曝光", "真人转化"
ROLES = (EXPOSURE, REAL)


@dataclass
class Decision:
    action: str            # accept | counter | decline | escalate
    amount: int = 0        # accept: agreed price; counter: our offer; escalate: suggested offer (0 = none)
    max_amount: int = 0    # the most we'd go to (stored so round 2 can use it)
    reason: str = ""       # short, for the user (Notion Flags), never for public logs


_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k)?", re.I)


def parse_price(text) -> float | None:
    """First dollar amount in a price string: "$80", "80 USD", "$50-100" -> 50, "1.2k" -> 1200."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text) if text > 0 else None
    m = _NUM.search(str(text))
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    if m.group(2):
        value *= 1000
    return value if value > 0 else None


def cpm(price: float, median_views: float | None) -> float | None:
    if not median_views or median_views <= 0:
        return None
    return price / (median_views / 1000)


def _down5(x: float) -> int:
    return int(math.floor(x / 5.0) * 5)


def _near5(x: float) -> int:
    return int(round(x / 5.0) * 5)


def guess_role(followers: float | None, median_views: float | None) -> str:
    """Starting guess only; the user's choice in Notion's 角色 column always wins.
    Small accounts whose posts reach well past their followers look like real people."""
    f, v = followers or 0, median_views or 0
    if f and f <= 20000 and v >= 0.05 * f:
        return REAL
    return EXPOSURE


def first_offer(price: float | None, followers: float | None, median_views: float | None, role: str) -> Decision:
    """Our answer to a creator's first quote."""
    if not price:
        return Decision("escalate", reason="回复里没有价格")
    if role not in ROLES:
        return Decision("escalate", reason="角色不确定（曝光 / 真人转化）")
    views = median_views or 0
    if role == EXPOSURE:
        if not views:
            return Decision("escalate", reason="曝光号但没有浏览数据，没法按 CPM 算")
        max_amount = min(_down5(EXPOSURE_MAX_CPM * views / 1000), CAP)
        if max_amount < MIN_OFFER:
            return Decision("decline", reason=f"曝光号浏览太低，CPM $5 只值 ${max_amount}")
        if price <= max_amount:
            return Decision("accept", amount=int(price), max_amount=max_amount, reason="报价在 CPM $5 以内")
        counter = max(MIN_OFFER, _down5(EXPOSURE_COUNTER_SHARE * max_amount))
        return Decision("counter", amount=counter, max_amount=max_amount,
                        reason=f"曝光号按浏览 CPM $5 估值，还价 ${counter}，最多 ${max_amount}")
    # real audience
    if followers and followers < TINY_FOLLOWERS and price >= TINY_HIGH_QUOTE:
        return Decision("escalate", amount=TINY_SUGGESTION,
                        reason=f"粉丝很少但报价高，建议问 ${TINY_SUGGESTION} 可不可以")
    if price > CAP:
        if not views:
            return Decision("escalate", reason="报价超过 $250，且没有浏览数据")
        counter = min(_near5(REAL_COUNTER_CPM * views / 1000), CAP)
        max_amount = min(_near5(REAL_MAX_CPM * views / 1000), CAP)
        return Decision("escalate", amount=counter, max_amount=max_amount,
                        reason=f"真人号报价超过 $250，建议还价 ${counter}，最多 ${max_amount}，超过就放弃")
    share = 1 / 3 if price > EXPENSIVE else 1 / 2
    counter = max(MIN_OFFER, _down5(price * share))
    return Decision("counter", amount=counter, max_amount=CAP, reason=f"真人号，对半还价 ${counter}")


def second_offer(price: float | None, our_offer: float, max_amount: float, median_views: float | None,
                 role: str, accepted_ours: bool = False, declined: bool = False) -> Decision:
    """Their answer to our counter."""
    if declined:
        return Decision("decline", reason="博主拒绝了")
    if accepted_ours:
        return Decision("accept", amount=int(our_offer), max_amount=int(max_amount or our_offer),
                        reason="博主接受了我们的还价")
    if not price:
        return Decision("escalate", reason="还价后的回复里没有新价格")
    if price <= our_offer:
        return Decision("accept", amount=int(price), max_amount=int(max_amount), reason="新价格不高于我们的还价")
    if price > CAP:
        return Decision("decline" if role == EXPOSURE else "escalate",
                        reason="还价后仍然超过 $250")
    if role == EXPOSURE:
        if max_amount and price <= max_amount:
            return Decision("accept", amount=int(price), max_amount=int(max_amount), reason="新价格在 CPM $5 以内")
        return Decision("decline", reason=f"曝光号新价格超过上限 ${int(max_amount or 0)}")
    c = cpm(price, median_views)
    if c is not None and c <= REAL_ACCEPT_MAX_CPM:
        return Decision("accept", amount=int(price), max_amount=CAP, reason="真人号，新价格在 $250 以内")
    return Decision("escalate", amount=int(our_offer), max_amount=int(price),
                    reason="真人号新价格偏贵（CPM 高或没有浏览数据），你来决定")


_DOLLAR = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")


def check_price_email(body: str, amount=None) -> str:
    """Last check before an email that talks money goes out. Returns "" if fine, else the reason
    it must not be sent. Guards against a broken amount like "Could you do 0" (a "$40" eaten by
    shell or format templating): the body must show a real "$N" amount above $0 and within the cap,
    matching `amount` when one is given, and no unfilled {placeholders}."""
    if re.search(r"\{[a-z_]+\}", body or ""):
        return "unfilled placeholder in the email"
    found = [float(x.replace(",", "")) for x in _DOLLAR.findall(body or "")]
    if not found:
        return "no $ amount in the email"
    if any(v <= 0 for v in found):
        return "$0 amount in the email"
    if any(v > CAP for v in found):
        return f"amount above the ${CAP} cap"
    if amount is not None:
        try:
            want = float(str(amount).replace("$", "").replace(",", "").strip())
        except ValueError:
            return "offer amount is not a number"
        if want <= 0:
            return "offer amount is empty or $0"
        if want not in found:
            return "email amount does not match the offer"
    return ""
