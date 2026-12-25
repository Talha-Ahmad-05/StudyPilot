"""Tests for prerequisite DAG topological sort, cycle naming, BFS, and unlock logic."""

from engine.graph import PrereqGraph
from pytest import raises

def test_topological_order_and_bfs_dependents()->None:
    """Verify Kahn topological ordering respects all edges and BFS lists dependents."""
    graph=PrereqGraph()
    edges=[(1,2),(1,3),(2,4),(3,4),(4,5)]
    for pre,top in edges:
        graph.add_edge(pre,top)
    graph.add_topic(6)

    order=graph.topological_order()
    assert set(order)=={1,2,3,4,5,6}
    pos={tid:i for i,tid in enumerate(order)}
    for pre,top in edges:
        assert pos[pre]<pos[top]

    assert graph.dependents(1)==[2,3,4,5]
    assert graph.dependents(5)==[]
    assert graph.dependents(99)==[]

def test_cycle_detection_raises_with_cycle_names()->None:
    """Verify cycles raise ValueError containing the participating topic IDs."""
    graph=PrereqGraph()
    graph.add_edge(10,20)
    graph.add_edge(20,30)
    graph.add_edge(30,10)

    with raises(ValueError) as exc_info:
        graph.topological_order()
    msg=str(exc_info.value)
    assert "10" in msg and "20" in msg and "30" in msg

    with raises(ValueError):
        graph.add_edge(7,7)

def test_unlocked_threshold_logic()->None:
    """Verify topics unlock only when every direct prerequisite meets threshold."""
    graph=PrereqGraph()
    graph.add_edge(1,3)
    graph.add_edge(2,3)
    graph.add_edge(3,4)

    assert graph.unlocked({},threshold=0.6)==[1,2]
    assert graph.unlocked({1:0.8,2:0.5},threshold=0.6)==[1,2]
    assert graph.unlocked({1:0.8,2:0.6},threshold=0.6)==[1,2,3]
    assert graph.unlocked({1:0.8,2:0.6,3:0.75},threshold=0.6)==[1,2,3,4]
