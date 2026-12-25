"""Bayesian Knowledge Tracing (2-state HMM) inference and grid-search fitting."""

from collections.abc import Sequence
from engine.models import BktParams
from math import log
from numpy import argmax,array,asarray,clip,float64,full,meshgrid
from numpy import log as np_log

def _clamp(value:float,lo:float=0.0,hi:float=1.0)->float:
    """Clamp scalar value to [lo,hi]."""
    return max(lo,min(hi,float(value)))

def predict_correct(p_known:float,params:BktParams)->float:
    """Predict probability of a correct response from current mastery belief."""
    p=_clamp(p_known)
    pred=p*(1.0-params.p_slip)+(1.0-p)*params.p_guess
    return _clamp(pred)

def update(p_known:float,correct:bool,params:BktParams)->float:
    """Compute Bayes posterior from guess/slip and apply HMM learning transition."""
    p=_clamp(p_known)
    if correct:
        num=p*(1.0-params.p_slip)
        den=num+(1.0-p)*params.p_guess
    else:
        num=p*params.p_slip
        den=num+(1.0-p)*(1.0-params.p_guess)
    posterior=num/den if den>1e-12 else p
    p_next=posterior+(1.0-posterior)*params.p_learn
    return _clamp(p_next)

def log_likelihood(sequences:Sequence[Sequence[bool|int]],params:BktParams)->float:
    """Compute total log-likelihood across observed binary practice sequences."""
    total=0.0
    for seq in sequences:
        p=params.p_init
        for obs in seq:
            pred=_clamp(predict_correct(p,params),1e-9,1.0-1e-9)
            total+=log(pred) if obs else log(1.0-pred)
            p=update(p,bool(obs),params)
    return total

def fit_params(sequences:Sequence[Sequence[bool|int]])->BktParams:
    """Fit BKT parameters via vectorized coarse grid search with guess,slip<=0.3."""
    non_empty=[asarray(seq,dtype=bool) for seq in sequences if len(seq)>0]
    if not non_empty:
        return BktParams()

    init_grid=array([0.1,0.2,0.3,0.4,0.5,0.6],dtype=float64)
    learn_grid=array([0.05,0.1,0.15,0.2,0.25,0.3,0.35],dtype=float64)
    guess_grid=array([0.05,0.1,0.15,0.2,0.25,0.3],dtype=float64)
    slip_grid=array([0.05,0.1,0.15,0.2,0.25,0.3],dtype=float64)

    g_i,g_l,g_g,g_s=meshgrid(init_grid,learn_grid,guess_grid,slip_grid,indexing="ij")
    p_i=g_i.ravel()
    p_l=g_l.ravel()
    p_g=g_g.ravel()
    p_s=g_s.ravel()

    ll=full(p_i.shape,0.0,dtype=float64)
    for seq in non_empty:
        p=p_i.copy()
        for obs in seq:
            pred=clip(p*(1.0-p_s)+(1.0-p)*p_g,1e-9,1.0-1e-9)
            if obs:
                ll+=np_log(pred)
                num=p*(1.0-p_s)
                den=num+(1.0-p)*p_g
            else:
                ll+=np_log(1.0-pred)
                num=p*p_s
                den=num+(1.0-p)*(1.0-p_g)
            post=num/clip(den,1e-12,None)
            p=clip(post+(1.0-post)*p_l,0.0,1.0)

    best=int(argmax(ll))
    return BktParams(
        p_init=float(p_i[best]),
        p_learn=float(p_l[best]),
        p_guess=float(p_g[best]),
        p_slip=float(p_s[best]),
    )
