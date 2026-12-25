"""Tests for exponential memory retention and half-life updates."""

from engine.forgetting import effective_mastery,MAX_HALF_LIFE,MIN_HALF_LIFE,retention,update_half_life
from pytest import approx

def test_retention_and_effective_mastery()->None:
    """Verify half-life exponential decay formula and effective mastery bounds."""
    assert retention(0.0,4.0)==approx(1.0)
    assert retention(4.0,4.0)==approx(0.5)
    assert retention(8.0,4.0)==approx(0.25)
    assert retention(5.0,0.0)==0.0

    assert effective_mastery(0.8,4.0,4.0)==approx(0.4)
    assert effective_mastery(1.5,0.0,4.0)==approx(1.0)
    assert effective_mastery(-0.2,2.0,4.0)==approx(0.0)

def test_update_half_life_growth_shrink_and_clamps()->None:
    """Verify confident success grows ~1.6x, wrong shrinks ~0.6x, with floor/cap."""
    grown=update_half_life(5.0,correct=True,confidence=1.0)
    shrunk=update_half_life(5.0,correct=False,confidence=0.5)
    assert grown==approx(5.0*1.6,rel=0.05)
    assert shrunk==approx(5.0*0.6,rel=0.05)

    assert update_half_life(MIN_HALF_LIFE,correct=False,confidence=1.0)==MIN_HALF_LIFE
    assert update_half_life(MAX_HALF_LIFE,correct=True,confidence=1.0)==MAX_HALF_LIFE
