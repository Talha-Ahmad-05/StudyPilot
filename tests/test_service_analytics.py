"""Tests for readiness, topic mastery, daily accuracy, streak, and study minutes."""

from datetime import datetime,timedelta,timezone
from pathlib import Path
from repository.database import init_database
from service.analytics import AnalyticsService
from service.auth import AuthService
from service.curriculum import CurriculumService
from service.planner import PlannerService
from service.practice import PracticeService

def test_analytics_metrics_reflect_real_activity(tmp_path:Path)->None:
    """Verify readiness, weakest topics, accuracy, streak, and study minutes."""
    db_file=tmp_path/"analytics.db"
    init_database(db_file)
    uid=AuthService(db_path=db_file).register("ana_user","Analyst","Pass1234").id
    cid=CurriculumService(db_path=db_file).add_from_template(uid,"Artificial Intelligence")
    prac=PracticeService(db_path=db_file)
    planner=PlannerService(db_path=db_file)
    analytics=AnalyticsService(db_path=db_file)

    base_readiness=analytics.readiness(uid,cid)
    now=datetime.now(timezone.utc)
    for day_back in (2,1,0):
        prompt=prac.next_question(uid,cid,seed=day_back+1)
        assert prompt is not None
        ts=(now-timedelta(days=day_back)).isoformat(timespec="seconds")
        prac.submit_answer(uid,prompt.id,prompt.correct_index,confidence=0.9,response_ms=30000,ts=ts)

    assert analytics.readiness(uid,cid)>base_readiness
    assert analytics.streak_days(uid)==3
    acc=analytics.accuracy_over_time(uid,course_id=cid)
    assert len(acc)==3
    assert all(row["accuracy"]==1.0 for row in acc)

    weak=analytics.weakest_topics(uid,cid,n=5)
    assert len(weak)==5
    assert weak[0]["effective_mastery"]<=weak[-1]["effective_mastery"]

    planner.build_plan(uid,cid,daily_minutes=120,days_until_exam=10)
    sched=planner.list_schedule(uid,cid)
    planner.mark_done(int(sched[0]["id"]))
    mins=analytics.study_minutes_by_day(uid,course_id=cid)
    assert len(mins)>0
    assert any(m["completed_minutes"]>0 for m in mins)
    assert any(m["practiced_minutes"]>0 for m in mins)
