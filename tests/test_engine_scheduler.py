"""Tests for CSP study scheduler, constraints, MRV heuristic, and relaxation."""

from engine.graph import PrereqGraph
from engine.models import Plan,TopicState
from engine.scheduler import build_schedule,select_mrv_variable
from pytest import MonkeyPatch

def _assert_valid_plan(
    plan:Plan,
    graph:PrereqGraph,
    days_until_exam:int,
    daily_minutes:int,
)->None:
    """Independently verify every CSP constraint and explanation alignment."""
    assert len(plan.explanations)==len(plan.slots)
    seen:dict[int,int]={}
    day_totals:dict[int,int]={}
    for slot,note in zip(plan.slots,plan.explanations):
        assert 0<=slot.day<days_until_exam
        assert slot.minutes>0
        assert slot.topic_id not in seen
        assert len(note.strip())>0
        seen[slot.topic_id]=slot.day
        day_totals[slot.day]=day_totals.get(slot.day,0)+slot.minutes

    for total in day_totals.values():
        assert total<=daily_minutes

    for tid,day in seen.items():
        for pre in graph.prerequisites(tid):
            if pre in seen:
                assert seen[pre]<=day

def test_valid_schedule_and_explanations()->None:
    """Verify feasible CSP input schedules all topics with valid prereqs and explanations."""
    graph=PrereqGraph()
    graph.add_edge(1,2)
    graph.add_edge(2,3)
    graph.add_topic(4)

    states=[
        TopicState(topic_id=1,p_known=0.32,half_life_days=5.0),
        TopicState(topic_id=2,p_known=0.50,half_life_days=5.0),
        TopicState(topic_id=3,p_known=0.70,half_life_days=5.0),
        TopicState(topic_id=4,p_known=0.40,half_life_days=5.0),
    ]
    names={1:"Graphs",2:"Search",3:"CSP",4:"Bayes"}
    plan=build_schedule(states,graph,days_until_exam=5,daily_minutes=90,topic_names=names)

    assert plan.relaxed is False
    assert plan.unscheduled==()
    assert len(plan.slots)==4
    _assert_valid_plan(plan,graph,days_until_exam=5,daily_minutes=90)
    by_id={s.topic_id:msg for s,msg in zip(plan.slots,plan.explanations)}
    assert "prerequisite of Search" in by_id[1]
    assert "0.32" in by_id[1]

def test_infeasible_relaxes_instead_of_crashing()->None:
    """Verify tight capacity scales minutes down first, then drops excess topics."""
    graph=PrereqGraph()
    graph.add_edge(1,2)
    graph.add_edge(2,3)
    states=[
        TopicState(topic_id=1,p_known=0.1),
        TopicState(topic_id=2,p_known=0.1),
        TopicState(topic_id=3,p_known=0.1),
    ]

    scaled_plan=build_schedule(states,graph,days_until_exam=3,daily_minutes=50)
    assert scaled_plan.relaxed is True
    assert scaled_plan.unscheduled==()
    assert len(scaled_plan.slots)==3
    _assert_valid_plan(scaled_plan,graph,days_until_exam=3,daily_minutes=50)

    dropped_plan=build_schedule(states,graph,days_until_exam=1,daily_minutes=20)
    assert dropped_plan.relaxed is True
    assert len(dropped_plan.slots)+len(dropped_plan.unscheduled)==3
    assert len(dropped_plan.unscheduled)>=1
    _assert_valid_plan(dropped_plan,graph,days_until_exam=1,daily_minutes=20)

    zero_plan=build_schedule(states,graph,days_until_exam=0,daily_minutes=60)
    assert zero_plan.relaxed is True
    assert zero_plan.slots==()
    assert zero_plan.unscheduled==(1,2,3)

def test_mrv_variable_ordering_used(monkeypatch:MonkeyPatch)->None:
    """Verify MRV with degree tie-break runs inside CSP search and picks tightest domains."""
    domains={1:[0,1,2],2:[1],3:[0,1]}
    degrees={1:3,2:1,3:2}
    assert select_mrv_variable([1,2,3],domains,degrees)==2
    assert select_mrv_variable([1,3],{1:[0,1],3:[0,1]},degrees)==1

    calls:list[int]=[]
    orig=select_mrv_variable

    def _spy(unassigned,doms,degs):
        picked=orig(unassigned,doms,degs)
        calls.append(picked)
        return picked

    monkeypatch.setattr("engine.scheduler.select_mrv_variable",_spy)
    graph=PrereqGraph()
    graph.add_edge(1,2)
    graph.add_edge(1,3)
    states=[TopicState(1,0.3),TopicState(2,0.4),TopicState(3,0.5)]
    plan=build_schedule(states,graph,days_until_exam=3,daily_minutes=90)
    assert len(calls)==3
    assert calls[0]==1
    _assert_valid_plan(plan,graph,days_until_exam=3,daily_minutes=90)
