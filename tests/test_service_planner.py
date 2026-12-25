"""Tests for CSP planner service persistence and completion tracking."""

from pathlib import Path
from repository.database import init_database
from service.auth import AuthService
from service.curriculum import CurriculumService
from service.planner import PlannerService

def test_build_plan_persists_and_mark_done(tmp_path:Path)->None:
    """Verify PlannerService builds valid CSP slots, persists schedule_items, and marks done."""
    db_file=tmp_path/"plan.db"
    init_database(db_file)
    uid=AuthService(db_path=db_file).register("plan_user","Planner","Pass1234").id
    cid=CurriculumService(db_path=db_file).add_from_template(uid,"Artificial Intelligence")
    planner=PlannerService(db_path=db_file)

    plan=planner.build_plan(uid,cid,daily_minutes=120,days_until_exam=14)
    assert len(plan.slots)>0
    assert len(plan.explanations)==len(plan.slots)

    saved=planner.list_schedule(uid,course_id=cid)
    assert len(saved)==len(plan.slots)
    assert all(row["status"]=="pending" for row in saved)

    first_id=int(saved[0]["id"])
    assert planner.mark_done(first_id) is True
    updated=planner.list_schedule(uid,course_id=cid)
    assert updated[0]["status"]=="done"
