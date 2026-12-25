"""Exponential forgetting curve and spaced-repetition half-life updates."""

MIN_HALF_LIFE=0.5
MAX_HALF_LIFE=90.0

def retention(days:float,half_life:float)->float:
    """Compute exponential memory retention 0.5**(days/half_life)."""
    if days<=0.0:
        return 1.0
    if half_life<=0.0:
        return 0.0
    return float(0.5**(days/half_life))

def effective_mastery(p_known:float,days:float,half_life:float)->float:
    """Scale mastery belief by exponential retention since last practice."""
    p=max(0.0,min(1.0,float(p_known)))
    return p*retention(days,half_life)

def update_half_life(half_life:float,correct:bool,confidence:float=0.5)->float:
    """Grow half-life up to ~1.6x on confident success or shrink ~0.6x on error."""
    conf=max(0.0,min(1.0,float(confidence)))
    base=max(MIN_HALF_LIFE,min(MAX_HALF_LIFE,float(half_life)))
    if correct:
        factor=1.2+0.4*conf
    else:
        factor=0.65-0.1*conf
    return max(MIN_HALF_LIFE,min(MAX_HALF_LIFE,base*factor))
