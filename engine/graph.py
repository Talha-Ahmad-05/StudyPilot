"""Prerequisite dependency DAG with Kahn topological sort, cycle naming, and BFS."""

from collections import deque
from collections.abc import Iterable,Mapping
from heapq import heappop,heappush

class PrereqGraph:
    """Directed acyclic prerequisite graph where edges point prereq_id -> topic_id."""

    def __init__(self)->None:
        """Initialize empty adjacency lists for topics and prerequisites."""
        self._nodes:set[int]=set()
        self._children:dict[int,set[int]]={}
        self._parents:dict[int,set[int]]={}

    def add_topic(self,topic_id:int)->None:
        """Register an isolated topic node if not already present."""
        if topic_id not in self._nodes:
            self._nodes.add(topic_id)
            self._children[topic_id]=set()
            self._parents[topic_id]=set()

    def add_edge(self,prereq_id:int,topic_id:int)->None:
        """Add directed prerequisite edge prereq_id -> topic_id."""
        if prereq_id==topic_id:
            raise ValueError(f"Prerequisite cycle detected: {prereq_id} -> {topic_id}")
        self.add_topic(prereq_id)
        self.add_topic(topic_id)
        self._children[prereq_id].add(topic_id)
        self._parents[topic_id].add(prereq_id)

    def topics(self)->list[int]:
        """Return all registered topic IDs in sorted order."""
        return sorted(self._nodes)

    def prerequisites(self,topic_id:int)->tuple[int,...]:
        """Return direct prerequisite IDs for a topic."""
        return tuple(sorted(self._parents.get(topic_id,())))

    def direct_dependents(self,topic_id:int)->tuple[int,...]:
        """Return direct dependent topic IDs unlocked by a topic."""
        return tuple(sorted(self._children.get(topic_id,())))

    def dependents(self,topic_id:int)->list[int]:
        """Return all transitive dependents reachable from topic_id via BFS."""
        if topic_id not in self._nodes:
            return []
        visited:set[int]={topic_id}
        queue:deque[int]=deque([topic_id])
        result:list[int]=[]
        while queue:
            cur=queue.popleft()
            for nxt in sorted(self._children.get(cur,())):
                if nxt not in visited:
                    visited.add(nxt)
                    result.append(nxt)
                    queue.append(nxt)
        return result

    def _find_cycle(self,subset:Iterable[int])->list[int]:
        """Locate one concrete directed cycle among remaining nodes via DFS."""
        allowed=set(subset)
        state:dict[int,int]={}
        stack:list[int]=[]

        def _dfs(node:int)->list[int]|None:
            state[node]=1
            stack.append(node)
            for nxt in sorted(self._children.get(node,())):
                if nxt not in allowed:
                    continue
                if state.get(nxt,0)==1:
                    idx=stack.index(nxt)
                    return stack[idx:]+[nxt]
                if state.get(nxt,0)==0:
                    found=_dfs(nxt)
                    if found is not None:
                        return found
            stack.pop()
            state[node]=2
            return None

        for node in sorted(allowed):
            if state.get(node,0)==0:
                found=_dfs(node)
                if found is not None:
                    return found
        return []

    def topological_order(self)->list[int]:
        """Compute deterministic topological ordering via Kahn's algorithm."""
        in_degree:dict[int,int]={n:len(self._parents[n]) for n in self._nodes}
        heap:list[int]=[]
        for node,deg in in_degree.items():
            if deg==0:
                heappush(heap,node)

        order:list[int]=[]
        while heap:
            cur=heappop(heap)
            order.append(cur)
            for nxt in sorted(self._children[cur]):
                in_degree[nxt]-=1
                if in_degree[nxt]==0:
                    heappush(heap,nxt)

        if len(order)!=len(self._nodes):
            remaining=[n for n,deg in in_degree.items() if deg>0]
            cycle=self._find_cycle(remaining)
            cycle_str=" -> ".join(str(x) for x in cycle) if cycle else ", ".join(str(x) for x in sorted(remaining))
            raise ValueError(f"Prerequisite cycle detected: {cycle_str}")
        return order

    def unlocked(self,mastery:Mapping[int,float],threshold:float=0.6)->list[int]:
        """Return topics whose direct prerequisites all meet the mastery threshold."""
        result:list[int]=[]
        for node in self.topics():
            if all(mastery.get(p,0.0)>=threshold for p in self._parents[node]):
                result.append(node)
        return result
