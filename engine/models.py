"""Immutable domain dataclasses for the StudyPilot AI engine."""

from dataclasses import dataclass

def _validate_prob(name:str,value:float)->None:
    """Validate that a probability parameter lies inside [0,1]."""
    if not 0.0<=value<=1.0:
        raise ValueError(f"{name} must be in [0,1], got {value}")

@dataclass(frozen=True)
class BktParams:
    """Four-parameter Bayesian Knowledge Tracing model configuration."""

    p_init:float=0.2
    p_learn:float=0.15
    p_guess:float=0.2
    p_slip:float=0.1

    def __post_init__(self)->None:
        """Ensure all four BKT probabilities lie within [0,1]."""
        _validate_prob("p_init",self.p_init)
        _validate_prob("p_learn",self.p_learn)
        _validate_prob("p_guess",self.p_guess)
        _validate_prob("p_slip",self.p_slip)

@dataclass(frozen=True)
class TopicState:
    """Snapshot of a student's mastery and memory state for one topic."""

    topic_id:int
    p_known:float=0.2
    half_life_days:float=3.0
    last_seen:float|None=None
    attempts:int=0

@dataclass(frozen=True)
class StudySlot:
    """Single scheduled study allocation for a topic on a day."""

    topic_id:int
    day:int
    minutes:int

@dataclass(frozen=True)
class Plan:
    """Complete CSP schedule output with unscheduled fallback and slot rationales."""

    slots:tuple[StudySlot,...]
    unscheduled:tuple[int,...]=()
    relaxed:bool=False
    explanations:tuple[str,...]=()
