"""One-off: sample small TikTok / Instagram affiliate creators (200-2,000 followers) to pick
example creators for the long-term affiliate campaign. Output is encrypted by the workflow."""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from outreach.sources.apify_instagram import ApifyInstagramSource  # noqa: E402
from outreach.sources.apify_tiktok import ApifyTikTokSource  # noqa: E402

LO, HI = 200, 2000
TK_TAGS = ["#newaffiliate", "#tiktokshopcreator", "#affiliatemarketingforbeginners", "#tiktokshopfinds", "#amazonfinds"]
IG_TAGS = ["#amazonstorefront", "#ltkfinds", "#shopmy", "#amazonfindsmom", "#newcreator", "#founditonamazon"]


def _post(p) -> dict:
    return {"url": p.url, "views": p.views, "likes": p.likes, "text": p.text[:200], "at": p.created_at}


def main(out_path: str) -> None:
    token = os.environ["APIFY_TOKEN"]
    out = []
    tk = ApifyTikTokSource(token, videos_per_page=30)
    seen: dict[str, dict] = {}
    for tag in TK_TAGS:
        try:
            for c, p in tk.search(tag, 2):
                d = seen.setdefault(c.username.lower(), {"platform": "tiktok", "handle": c.username, "name": c.name,
                                                         "url": c.profile_url, "followers": c.followers, "bio": c.bio,
                                                         "tags": set(), "posts": []})
                d["tags"].add(tag)
                d["posts"].append(_post(p))
        except Exception as e:  # keep going when one tag fails
            print("tiktok", tag, "failed:", type(e).__name__)
    out += [d for d in seen.values() if LO <= d["followers"] <= HI]
    print("tiktok pool", len(seen), "in range", len(out))

    ig = ApifyInstagramSource(token, posts_per_page=30)
    owners: dict[str, dict] = {}
    creators = {}
    for tag in IG_TAGS:
        try:
            for c, p in ig.search(tag, 2):
                k = c.username.lower()
                creators.setdefault(k, c)
                d = owners.setdefault(k, {"tags": set(), "posts": []})
                d["tags"].add(tag)
                d["posts"].append(_post(p))
        except Exception as e:
            print("instagram", tag, "failed:", type(e).__name__)
    cl = list(creators.values())[:220]
    try:
        ig.enrich(cl)
    except Exception as e:
        print("enrich failed:", type(e).__name__)
    n = 0
    for c in cl:
        if LO <= c.followers <= HI:
            d = owners[c.username.lower()]
            out.append({"platform": "instagram", "handle": c.username, "name": c.name, "url": c.profile_url,
                        "followers": c.followers, "bio": c.bio, "website": c.website, **d})
            n += 1
    print("instagram pool", len(creators), "enriched", len(cl), "in range", n)
    for d in out:
        d["tags"] = sorted(d["tags"])
    with open(out_path, "w") as f:
        json.dump(out, f)


if __name__ == "__main__":
    main(sys.argv[1])
