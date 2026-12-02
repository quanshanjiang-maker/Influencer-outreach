from outreach import negotiate as N


def test_parse_price():
    assert N.parse_price("$80") == 80
    assert N.parse_price("80 USD per quote") == 80
    assert N.parse_price("$50-100") == 50
    assert N.parse_price("1.2k") == 1200
    assert N.parse_price("") is None and N.parse_price("free") is None


def test_exposure_60k_quote_200_counters_40_max_50():
    d = N.first_offer(200, 60000, 10000, N.EXPOSURE)
    assert (d.action, d.amount, d.max_amount) == ("counter", 40, 50)


def test_exposure_accepts_within_cpm5():
    assert N.first_offer(40, 60000, 10000, N.EXPOSURE).action == "accept"


def test_exposure_second_round_above_max_declines_without_asking():
    assert N.second_offer(80, 40, 50, 10000, N.EXPOSURE).action == "decline"
    d = N.second_offer(50, 40, 50, 10000, N.EXPOSURE)
    assert (d.action, d.amount) == ("accept", 50)


def test_real_normal_quote_counters_half():
    d = N.first_offer(120, 8000, 3000, N.REAL)
    assert (d.action, d.amount) == ("counter", 60)


def test_real_tiny_followers_high_quote_escalates_with_30():
    d = N.first_offer(250, 1000, 500, N.REAL)
    assert (d.action, d.amount) == ("escalate", 30)


def test_real_4k_median_15k_quote_500_suggests_150_to_about_200():
    d = N.first_offer(500, 4000, 15000, N.REAL)
    assert d.action == "escalate" and d.amount == 150 and 190 <= d.max_amount <= 200


def test_real_9k_quote_400_suggests_100_to_150():
    d = N.first_offer(400, 9000, 10000, N.REAL)
    assert d.action == "escalate" and 100 <= d.amount <= 150 and d.max_amount <= 150


def test_never_above_cap():
    assert N.second_offer(260, 100, 250, 50000, N.REAL).action == "escalate"
    assert N.second_offer(260, 40, 50, 50000, N.EXPOSURE).action == "decline"


def test_they_accept_our_counter():
    d = N.second_offer(None, 40, 50, 10000, N.EXPOSURE, accepted_ours=True)
    assert (d.action, d.amount) == ("accept", 40)


def test_missing_data_escalates():
    assert N.first_offer(None, 5000, 1000, N.REAL).action == "escalate"
    assert N.first_offer(100, 60000, None, N.EXPOSURE).action == "escalate"
    assert N.first_offer(100, 5000, 1000, "").action == "escalate"


def test_price_email_check_blocks_broken_amounts():
    ok = "Would $40 work for one quote post?"
    assert N.check_price_email(ok, 40) == ""
    assert N.check_price_email("Could you do 0 for one quote post?", 40)      # the $40 got eaten
    assert N.check_price_email("Could you do $0 for one quote post?", 0)
    assert N.check_price_email("Would $ work?", 40)
    assert N.check_price_email("Would $40 work?", "")                         # empty offer
    assert N.check_price_email("Would $30 work?", 40)                         # mismatch
    assert N.check_price_email("Would ${amount} work?", 40)                   # unfilled
    assert N.check_price_email("Would $400 work?", 400)                       # above the cap
