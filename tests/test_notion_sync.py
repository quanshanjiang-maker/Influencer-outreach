from outreach.notion_sync import FLAG_MARK, handle_key, plan_update


def sel(v):
    return {"type": "select", "select": {"name": v} if v else None}


def rt(v):
    return {"type": "rich_text", "rich_text": [{"plain_text": v}] if v else []}


REC = {"handle": "alice", "campaign": "AEO Desk Launch", "status": "Contacted", "role": "真人转化",
       "followers": 4200, "median_views": 1500, "quote": "", "flag": ""}


def test_handle_key():
    assert handle_key("@Alice") == handle_key("https://x.com/alice") == "alice"


def test_new_row_has_title_campaign_status_role():
    p = plan_update(None, REC)
    assert p["Handle"]["title"][0]["text"]["content"] == "alice"
    assert p["Campaign"]["multi_select"] == [{"name": "AEO Desk Launch"}]
    assert p["Outreach status"]["select"]["name"] == "Contacted"
    assert p["角色"]["select"]["name"] == "真人转化"
    assert p["Followers (k)"]["number"] == 4.2


def test_existing_creator_gets_campaign_added_not_replaced():
    ex = {"Campaign": {"type": "multi_select", "multi_select": [{"name": "X-Black Friday"}]},
          "Outreach status": sel("Confirmed")}
    p = plan_update(ex, REC)
    assert p["Campaign"]["multi_select"] == [{"name": "X-Black Friday"}, {"name": "AEO Desk Launch"}]
    assert "Outreach status" not in p  # user's Confirmed is never touched


def test_user_edits_win():
    ex = {"角色": sel("曝光"), "Followers (k)": {"type": "number", "number": 9.9},
          "Outreach status": sel("Negotiating"), "Flags": rt("【私信】call first")}
    p = plan_update(ex, {**REC, "status": "Contacted", "flag": "需要你决定"})
    assert "角色" not in p and "Followers (k)" not in p
    assert "Outreach status" not in p   # never moves backwards
    assert "Flags" not in p             # user's own flag stays


def test_locked_fills_price_and_backup():
    p = plan_update({"Outreach status": sel("Negotiating")}, {**REC, "status": "Locked", "agreed_price": 40})
    assert p["Outreach status"]["select"]["name"] == "Locked"
    assert p["Final price ($)"]["number"] == 40
    assert p["Backup 备选"]["checkbox"] is True
    assert p["合作类型"]["select"]["name"] == "备选 Backup"


def test_our_flag_is_replaced_and_cleared():
    ex = {"Flags": rt(FLAG_MARK + "old")}
    assert plan_update(ex, {**REC, "flag": "new"})["Flags"]["rich_text"][0]["text"]["content"] == FLAG_MARK + "new"
    assert plan_update(ex, {**REC, "flag": ""})["Flags"]["rich_text"][0]["text"]["content"] == ""
