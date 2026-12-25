"""Thompson sampling topic selector and target-success difficulty matcher."""

from collections.abc import Mapping,Sequence
from engine.bkt import predict_correct
from engine.models import BktParams
from numpy.random import default_rng

class ThompsonSelector:
    """Beta-Bernoulli bandit selecting weak, high-weight unlocked topics."""

    def __init__(self,seed:int|None=None)->None:
        """Initialize selector with a deterministic PRNG seed when supplied."""
        self._rng=default_rng(seed)
        self._arms:dict[int,tuple[int,int]]={}

    def record(self,topic_id:int,correct:bool)->None:
        """Update hit/miss counts for one topic arm."""
        hits,misses=self._arms.get(topic_id,(0,0))
        if correct:
            self._arms[topic_id]=(hits+1,misses)
        else:
            self._arms[topic_id]=(hits,misses+1)

    def arm_params(self,topic_id:int)->tuple[int,int]:
        """Return Beta(alpha,beta) parameters (1+misses,1+hits) for a topic."""
        hits,misses=self._arms.get(topic_id,(0,0))
        return 1+misses,1+hits

    def select(
        self,
        unlocked_topics:Sequence[int],
        effective_masteries:Mapping[int,float],
        weights:Mapping[int,float]|None=None,
        stats:Mapping[int,tuple[int,int]]|None=None,
    )->int|None:
        """Sample weakness from Beta(1+misses,1+hits) and maximize priority score."""
        candidates=sorted(set(unlocked_topics))
        if not candidates:
            return None

        best_topic=candidates[0]
        best_score=-1.0
        for tid in candidates:
            hits,misses=stats.get(tid,(0,0)) if stats is not None else self._arms.get(tid,(0,0))
            alpha=float(1+misses)
            beta=float(1+hits)
            weakness=float(self._rng.beta(alpha,beta))
            weight=float(weights.get(tid,1.0)) if weights is not None else 1.0
            eff=max(0.0,min(1.0,float(effective_masteries.get(tid,0.0))))
            score=weakness*max(0.0,weight)*(1.0-eff)
            if score>best_score:
                best_score=score
                best_topic=tid
        return best_topic

def choose_difficulty(p_known:float,params:BktParams,target_success:float=0.7)->float:
    """Choose question difficulty in [0.1,0.95] targeting ~0.7 predicted success."""
    p_base=predict_correct(p_known,params)
    diff=0.5+(p_base-target_success)/0.5
    return max(0.1,min(0.95,float(diff)))
