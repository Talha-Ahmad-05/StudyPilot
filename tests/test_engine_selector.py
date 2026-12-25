"""Tests for Thompson sampling topic selection and difficulty targeting."""

from engine.models import BktParams
from engine.selector import choose_difficulty,ThompsonSelector

def test_seeded_determinism()->None:
    """Verify identical seeds produce identical topic selection sequences."""
    unlocked=[1,2,3,4]
    mastery={1:0.3,2:0.4,3:0.5,4:0.6}
    weights={1:1.0,2:1.5,3:1.0,4:2.0}

    sel_a=ThompsonSelector(seed=42)
    sel_b=ThompsonSelector(seed=42)
    seq_a=[sel_a.select(unlocked,mastery,weights) for _ in range(12)]
    seq_b=[sel_b.select(unlocked,mastery,weights) for _ in range(12)]
    assert seq_a==seq_b
    assert sel_a.select([],mastery) is None

def test_prefers_weak_unlocked_topics()->None:
    """Verify selector strongly favors weak topics with misses over mastered ones."""
    sel=ThompsonSelector(seed=11)
    for _ in range(6):
        sel.record(1,False)
        sel.record(2,True)
    mastery={1:0.2,2:0.9,3:0.85}
    picks=[sel.select([1,2,3],mastery,{1:1.0,2:1.0,3:1.0}) for _ in range(30)]
    assert picks.count(1)>=25

def test_choose_difficulty_targets_success_and_bounds()->None:
    """Verify recommended difficulty increases with mastery and stays bounded."""
    params=BktParams(p_init=0.2,p_learn=0.15,p_guess=0.2,p_slip=0.1)
    d_low=choose_difficulty(0.1,params)
    d_mid=choose_difficulty(0.6,params)
    d_high=choose_difficulty(0.95,params)
    assert 0.1<=d_low<=d_mid<=d_high<=0.95
    assert abs(choose_difficulty(0.7,BktParams(0.5,0.1,0.0,0.0),target_success=0.7)-0.5)<1e-6
