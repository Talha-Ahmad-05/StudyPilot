"""CSP study plan generation and schedule persistence service."""

from datetime import date,datetime,timedelta,timezone
from engine.graph import PrereqGraph
from engine.models import Plan,TopicState
from engine.scheduler import build_schedule
from pathlib import Path
from repository.store import get_course,list_mastery_states,list_prerequisite_edges,list_schedule_items,list_topics,mark_schedule_item_done,replace_course_schedule
from service.exceptions import ValidationError
from service.practice import DEFAULT_BKT,DEFAULT_HALF_LIFE
from typing import Any

def _days_until(exam_date_str:str|None,today:date)->int:
    """Compute non-negative days remaining until exam_date_str."""
    if not exam_date_str:
        return 14
    parsed=date.fromisoformat(exam_date_str[:10])
    return max(0,(parsed-today).days)

class PlannerService:
    """Builds conflict-free CSP study plans and persists daily schedule items."""

    def __init__(self,db_path:Path|None=None)->None:
        """Bind planner service to configured or custom SQLite database."""
        self._db_path=db_path

    def build_plan(
        self,
        user_id:int,
        course_id:int,
        daily_minutes:int=120,
        days_until_exam:int|None=None,
    )->Plan:
        """Generate a CSP plan from mastery/prerequisites and save schedule_items."""
        course=get_course(course_id,db_path=self._db_path)
        if course is None:
            raise ValidationError(f"Course {course_id} not found.")

        topics=list_topics(course_id,db_path=self._db_path)
        if not topics:
            return Plan(slots=(),unscheduled=(),relaxed=False,explanations=())

        now=datetime.now(timezone.utc)
        today=now.date()
        horizon=days_until_exam if days_until_exam is not None else _days_until(course["exam_date"],today)

        mastery_rows=list_mastery_states(user_id,course_id,db_path=self._db_path)
        topic_names:dict[int,str]={}
        states:list[TopicState]=[]
        graph=PrereqGraph()

        for row in topics:
            tid=int(row["id"])
            topic_names[tid]=str(row["name"])
            graph.add_topic(tid)
            ms=mastery_rows.get(tid)
            if ms is None:
                states.append(TopicState(topic_id=tid,p_known=DEFAULT_BKT.p_init,half_life_days=DEFAULT_HALF_LIFE))
            else:
                last_seen_days:float|None=None
                if ms["last_seen"]:
                    seen=datetime.fromisoformat(str(ms["last_seen"]))
                    if seen.tzinfo is None:
                        seen=seen.replace(tzinfo=timezone.utc)
                    elapsed=max(0.0,(now-seen).total_seconds()/86400.0)
                    last_seen_days=-elapsed
                states.append(
                    TopicState(
                        topic_id=tid,
                        p_known=float(ms["p_known"]),
                        half_life_days=float(ms["half_life_days"]),
                        last_seen=last_seen_days,
                        attempts=int(ms["attempts"]),
                    )
                )

        for p_id,t_id in list_prerequisite_edges(course_id,db_path=self._db_path):
            if p_id in topic_names and t_id in topic_names:
                graph.add_edge(p_id,t_id)

        plan=build_schedule(
            states=states,
            graph=graph,
            days_until_exam=horizon,
            daily_minutes=daily_minutes,
            topic_names=topic_names,
            current_day=0.0,
        )

        rows_to_save=[
            (slot.topic_id,(today+timedelta(days=slot.day)).isoformat(),slot.minutes)
            for slot in plan.slots
        ]
        replace_course_schedule(user_id,course_id,rows_to_save,db_path=self._db_path)
        return plan

    def mark_done(self,item_id:int)->bool:
        """Mark persisted schedule item done."""
        return mark_schedule_item_done(item_id,db_path=self._db_path)

    def list_schedule(self,user_id:int,course_id:int|None=None)->list[dict[str,Any]]:
        """Return persisted schedule items for user_id."""
        return list_schedule_items(user_id,course_id=course_id,db_path=self._db_path)
