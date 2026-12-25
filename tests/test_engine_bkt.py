"""Tests for Bayesian Knowledge Tracing inference and parameter fitting."""

from engine.bkt import fit_params,log_likelihood,predict_correct,update
from engine.models import BktParams
from numpy.random import default_rng

def _simulate_sequences(params:BktParams,n_seq:int=120,seq_len:int=18,seed:int=7)->list[list[int]]:
    """Generate synthetic student observation sequences from a true BKT model."""
    rng=default_rng(seed)
    sequences:list[list[int]]=[]
    for _ in range(n_seq):
        learned=bool(rng.random()<params.p_init)
        seq:list[int]=[]
        for _ in range(seq_len):
            p_corr=(1.0-params.p_slip) if learned else params.p_guess
            seq.append(1 if rng.random()<p_corr else 0)
            if not learned and rng.random()<params.p_learn:
                learned=True
        sequences.append(seq)
    return sequences

def test_posterior_direction_and_bounds()->None:
    """Verify posterior rises after correct, drops after wrong, and stays in [0,1]."""
    params=BktParams(p_init=0.3,p_learn=0.1,p_guess=0.2,p_slip=0.1)
    p_after_hit=update(0.4,True,params)
    p_after_miss=update(0.4,False,params)
    assert p_after_hit>0.4
    assert p_after_miss<0.4+params.p_learn

    no_learn=BktParams(p_init=0.5,p_learn=0.0,p_guess=0.2,p_slip=0.1)
    assert update(0.5,True,no_learn)>0.5
    assert update(0.5,False,no_learn)<0.5

    for edge in (0.0,0.5,1.0):
        for obs in (True,False):
            val=update(edge,obs,params)
            pred=predict_correct(val,params)
            assert 0.0<=val<=1.0
            assert 0.0<=pred<=1.0

def test_fit_params_recovers_simulated_parameters()->None:
    """Verify coarse grid search recovers parameters within tolerance and bounds."""
    true_params=BktParams(p_init=0.2,p_learn=0.2,p_guess=0.15,p_slip=0.1)
    sequences=_simulate_sequences(true_params,n_seq=150,seq_len=20,seed=19)
    fitted=fit_params(sequences)

    assert fitted.p_guess<=0.3
    assert fitted.p_slip<=0.3
    assert abs(fitted.p_init-true_params.p_init)<=0.15
    assert abs(fitted.p_learn-true_params.p_learn)<=0.15
    assert abs(fitted.p_guess-true_params.p_guess)<=0.10
    assert abs(fitted.p_slip-true_params.p_slip)<=0.10
    assert log_likelihood(sequences,fitted)>=log_likelihood(sequences,BktParams(0.5,0.05,0.3,0.3))
    assert fit_params([])==BktParams()
