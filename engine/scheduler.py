"""CSP study scheduler with MRV, degree tie-break, forward checking, and relaxation."""

from collections.abc import Mapping,Sequence
from engine.forgetting import effective_mastery
from engine.graph import PrereqGraph
from engine.models import Plan,StudySlot,TopicState

def _topic_eff_mastery(state:TopicState,current_day:float)->float:
    """Compute current effective mastery accounting for decay when last_seen exists."""
    if state.last_seen is None:
        return max(0.0,min(1.0,float(state.p_known)))
    elapsed=max(0.0,float(current_day-state.last_seen))
    return effective_mastery(state.p_known,elapsed,state.half_life_days)

def _raw_minutes(eff_mastery:float,base_minutes:int=90,min_minutes:int=15)->int:
    """Compute required study minutes proportional to the mastery gap."""
    gap=max(0.0,1.0-eff_mastery)
    return max(min_minutes,int(round(base_minutes*gap)))

def select_mrv_variable(
    unassigned:Sequence[int],
    domains:Mapping[int,list[int]],
    degrees:Mapping[int,int],
)->int:
    """Select next variable using MRV, degree tie-break, then lowest topic ID."""
    return min(unassigned,key=lambda tid:(len(domains[tid]),-degrees.get(tid,0),tid))

def _solve_csp(
    topic_ids:list[int],
    minutes_map:dict[int,int],
    prereqs:dict[int,tuple[int,...]],
    dependents:dict[int,tuple[int,...]],
    days_until_exam:int,
    daily_minutes:int,
    max_nodes:int=50000,
)->dict[int,int]|None:
    """Run backtracking search with MRV, degree tie-break, and forward checking."""
    if not topic_ids:
        return {}
    if days_until_exam<=0 or daily_minutes<=0:
        return None

    active=set(topic_ids)
    degrees={tid:len(prereqs[tid])+len(dependents[tid]) for tid in topic_ids}
    domains:dict[int,list[int]]={}
    for tid in topic_ids:
        if minutes_map[tid]>daily_minutes:
            return None
        domains[tid]=list(range(days_until_exam))

    used_minutes=[0]*days_until_exam
    assignment:dict[int,int]={}
    nodes_visited=[0]

    def _forward_check(
        var:int,
        day:int,
        cur_domains:dict[int,list[int]],
    )->dict[int,list[int]]|None:
        nxt_domains:dict[int,list[int]]={}
        for other,dom in cur_domains.items():
            if other==var or other in assignment:
                continue
            need=minutes_map[other]
            is_pre=other in prereqs[var]
            is_dep=other in dependents[var]
            filtered=[
                d for d in dom
                if used_minutes[d]+need<=daily_minutes
                and (not is_pre or d<=day)
                and (not is_dep or d>=day)
            ]
            if not filtered:
                return None
            nxt_domains[other]=filtered
        return nxt_domains

    def _backtrack(cur_domains:dict[int,list[int]])->bool:
        if len(assignment)==len(active):
            return True
        nodes_visited[0]+=1
        if nodes_visited[0]>max_nodes:
            return False

        unassigned=[tid for tid in topic_ids if tid not in assignment]
        var=select_mrv_variable(unassigned,cur_domains,degrees)
        need=minutes_map[var]

        for day in cur_domains[var]:
            if used_minutes[day]+need>daily_minutes:
                continue
            if any(assignment[p]>day for p in prereqs[var] if p in assignment):
                continue
            if any(assignment[c]<day for c in dependents[var] if c in assignment):
                continue

            assignment[var]=day
            used_minutes[day]+=need
            nxt_domains=_forward_check(var,day,cur_domains)
            if nxt_domains is not None and _backtrack(nxt_domains):
                return True
            used_minutes[day]-=need
            del assignment[var]
        return False

    if _backtrack(domains):
        return dict(assignment)
    return None

def _build_explanations(
    slots:tuple[StudySlot,...],
    mastery_map:Mapping[int,float],
    dependents_map:Mapping[int,tuple[int,...]],
    topic_names:Mapping[int,str]|None,
    relaxed:bool,
    scaled:bool,
)->tuple[str,...]:
    """Generate a plain-language rationale string for each scheduled slot."""
    out:list[str]=[]
    for slot in slots:
        tid=slot.topic_id
        eff=mastery_map.get(tid,0.0)
        deps=dependents_map.get(tid,())
        if deps:
            dep_id=deps[0]
            dep_label=topic_names[dep_id] if topic_names and dep_id in topic_names else f"Topic {dep_id}"
            msg=f"scheduled early because it is a prerequisite of {dep_label} and mastery is {eff:.2f}"
        elif eff<0.5:
            msg=f"prioritized on day {slot.day+1} because mastery is {eff:.2f}"
        else:
            msg=f"scheduled on day {slot.day+1} for {slot.minutes} min review at mastery {eff:.2f}"
        if scaled:
            msg+=" (minutes scaled to fit capacity)"
        elif relaxed:
            msg+=" (relaxed schedule)"
        out.append(msg)
    return tuple(out)

def build_schedule(
    states:Sequence[TopicState],
    graph:PrereqGraph,
    days_until_exam:int,
    daily_minutes:int,
    topic_names:Mapping[int,str]|None=None,
    base_minutes:int=90,
    min_minutes:int=15,
    current_day:float=0.0,
)->Plan:
    """Build a constraint-satisfying study plan, relaxing step by step if infeasible."""
    if not states:
        return Plan(slots=(),unscheduled=(),relaxed=False,explanations=())

    state_map={s.topic_id:s for s in states}
    topic_ids=list(state_map.keys())
    if days_until_exam<=0 or daily_minutes<=0:
        return Plan(slots=(),unscheduled=tuple(sorted(topic_ids)),relaxed=True,explanations=())

    topo=graph.topological_order()
    topo_rank={tid:idx for idx,tid in enumerate(topo)}
    ordered_ids=sorted(topic_ids,key=lambda tid:(topo_rank.get(tid,len(topo)),tid))

    active_set=set(ordered_ids)
    prereqs={tid:tuple(p for p in graph.prerequisites(tid) if p in active_set) for tid in ordered_ids}
    dependents={tid:tuple(d for d in graph.direct_dependents(tid) if d in active_set) for tid in ordered_ids}

    mastery_map={tid:_topic_eff_mastery(state_map[tid],current_day) for tid in ordered_ids}
    strict_minutes={tid:_raw_minutes(mastery_map[tid],base_minutes,min_minutes) for tid in ordered_ids}

    solved=_solve_csp(ordered_ids,strict_minutes,prereqs,dependents,days_until_exam,daily_minutes)
    if solved is not None:
        slots=tuple(sorted((StudySlot(topic_id=tid,day=d,minutes=strict_minutes[tid]) for tid,d in solved.items()),key=lambda s:(s.day,s.topic_id)))
        explanations=_build_explanations(slots,mastery_map,dependents,topic_names,relaxed=False,scaled=False)
        return Plan(slots=slots,unscheduled=(),relaxed=False,explanations=explanations)

    best_scaled_minutes=dict(strict_minutes)
    for scale in (0.75,0.5,0.25):
        floor_m=min(min_minutes,daily_minutes)
        scaled_minutes={tid:max(floor_m,int(round(strict_minutes[tid]*scale))) for tid in ordered_ids}
        best_scaled_minutes=scaled_minutes
        solved=_solve_csp(ordered_ids,scaled_minutes,prereqs,dependents,days_until_exam,daily_minutes)
        if solved is not None:
            slots=tuple(sorted((StudySlot(topic_id=tid,day=d,minutes=scaled_minutes[tid]) for tid,d in solved.items()),key=lambda s:(s.day,s.topic_id)))
            explanations=_build_explanations(slots,mastery_map,dependents,topic_names,relaxed=True,scaled=True)
            return Plan(slots=slots,unscheduled=(),relaxed=True,explanations=explanations)

    # Step 2 relaxation: drop lowest-priority topics until remaining subset fits
    drop_order=sorted(
        ordered_ids,
        key=lambda tid:(len(graph.dependents(tid)),-mastery_map[tid],-topo_rank.get(tid,0),-tid),
    )
    kept=list(ordered_ids)
    dropped:list[int]=[]
    while kept:
        victim=drop_order.pop(0) if drop_order else kept[-1]
        if victim in kept:
            kept.remove(victim)
            dropped.append(victim)
        if not kept:
            break
        kept_set=set(kept)
        sub_pre={tid:tuple(p for p in prereqs[tid] if p in kept_set) for tid in kept}
        sub_dep={tid:tuple(d for d in dependents[tid] if d in kept_set) for tid in kept}
        solved=_solve_csp(kept,best_scaled_minutes,sub_pre,sub_dep,days_until_exam,daily_minutes)
        if solved is not None:
            slots=tuple(sorted((StudySlot(topic_id=tid,day=d,minutes=best_scaled_minutes[tid]) for tid,d in solved.items()),key=lambda s:(s.day,s.topic_id)))
            explanations=_build_explanations(slots,mastery_map,sub_dep,topic_names,relaxed=True,scaled=True)
            return Plan(slots=slots,unscheduled=tuple(sorted(dropped)),relaxed=True,explanations=explanations)

    return Plan(slots=(),unscheduled=tuple(sorted(ordered_ids)),relaxed=True,explanations=())
