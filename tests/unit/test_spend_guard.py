import pytest
from collector.spend_guard import SpendGuard, SpendLimitExceeded


def test_accumulates_cost():
    g = SpendGuard(limit_usd=100.0)
    g.add_tokens(1_000_000)  # 1M tokens * 0.00011/1k = $0.11
    assert round(g.spent_usd, 4) == 0.11


def test_raises_when_over_limit():
    g = SpendGuard(limit_usd=0.10)
    with pytest.raises(SpendLimitExceeded) as exc:
        g.add_tokens(1_000_000)  # $0.11 > $0.10
    assert exc.value.spent_usd > 0.10


def test_seeded_guard_counts_initial_tokens():
    g = SpendGuard(limit_usd=100.0, initial_tokens=1_000_000)
    assert g.tokens == 1_000_000 and round(g.spent_usd, 4) == 0.11


def test_check_raises_when_seed_already_over_limit():
    with pytest.raises(SpendLimitExceeded):
        SpendGuard(limit_usd=0.10, initial_tokens=1_000_000).check()
    SpendGuard(limit_usd=1.0, initial_tokens=1_000_000).check()  # under limit: no raise


def test_add_tokens_counts_on_top_of_seed():
    g = SpendGuard(limit_usd=100.0, initial_tokens=500_000)
    g.add_tokens(500_000)
    assert g.tokens == 1_000_000


# Defence in depth: a limit that never halts (nan compares false, inf never exceeded) must not reach the guard.
@pytest.mark.parametrize("limit", [float("nan"), float("inf"), float("-inf"), 0.0, -1.0])
def test_constructor_refuses_a_non_finite_or_non_positive_limit(limit):
    with pytest.raises(ValueError, match="spend limit"):
        SpendGuard(limit_usd=limit)
