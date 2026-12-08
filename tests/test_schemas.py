from booked_services import schemas


def by_rule(results):
    return {r.rule.split(" ")[1]: r for r in results}


def test_acp_allowance_cannot_carry_deposit_and_balance():
    r = by_rule(schemas.acp())
    assert r["S1/R3"].ok
    assert not r["S2"].ok and r["S2"].detail == "'deposit_and_balance' is not one of ['one_time']"
    assert not r["S6"].ok and "'final_not_before' was unexpected" in r["S6"].detail


def test_ucp_payment_term_carries_deposit_and_balance_but_has_no_f():
    r = by_rule(schemas.ucp())
    assert r["S2"].ok
    assert not r["S6"].ok and "additionalProperties is True" in r["S6"].detail
