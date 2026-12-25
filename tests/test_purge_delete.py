"""Tests for secure purge deletion of courses and accounts with zero leftover bytes."""

from pathlib import Path
from repository.database import get_connection,init_database
from service.analytics import AnalyticsService
from service.auth import AuthService
from service.curriculum import CurriculumService
from service.planner import PlannerService
from service.practice import PracticeService
from sqlite3 import DatabaseError

def _setup_two_users(db_path:Path)->tuple[AuthService,CurriculumService,PracticeService,PlannerService,AnalyticsService,int,int,int,int]:
    """Create two users with courses, topics, questions, events, mastery, and schedule items."""
    init_database(db_path)
    auth=AuthService(db_path=db_path)
    curr=CurriculumService(db_path=db_path)
    prac=PracticeService(db_path=db_path)
    plan=PlannerService(db_path=db_path)
    ana=AnalyticsService(db_path=db_path)

    reg_a=auth.register("purge_alice_99","Alice Purge","Pass12345")
    reg_b=auth.register("keep_bob_88","Bob Keep","Pass12345")
    uid_a=reg_a.profile.id
    uid_b=reg_b.profile.id

    cid_a=curr.add_from_template(uid_a,"Artificial Intelligence")
    cid_b=curr.add_from_template(uid_b,"Computer Networks")

    q_a=prac.next_question(uid_a,cid_a,seed=1)
    assert q_a is not None
    prac.submit_answer(uid_a,q_a.id,0,0.8,1200)
    plan.build_plan(uid_a,cid_a,daily_minutes=90,days_until_exam=5)

    q_b=prac.next_question(uid_b,cid_b,seed=1)
    assert q_b is not None
    prac.submit_answer(uid_b,q_b.id,0,0.8,1000)
    plan.build_plan(uid_b,cid_b,daily_minutes=90,days_until_exam=5)

    return auth,curr,prac,plan,ana,uid_a,cid_a,uid_b,cid_b

def test_delete_course_purges_all_rows_and_raw_bytes_and_readd_starts_fresh(tmp_path:Path)->None:
    """Deleting a course leaves zero rows and zero raw DB bytes, and re-adding starts fresh."""
    db_path=tmp_path/"purge_course.db"
    _auth,curr,prac,_plan,ana,uid_a,cid_a,uid_b,cid_b=_setup_two_users(db_path)

    assert curr.delete_course(cid_a) is True

    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM courses WHERE id=?",(cid_a,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM topics WHERE course_id=?",(cid_a,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM events WHERE user_id=?",(uid_a,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM mastery_state WHERE user_id=?",(uid_a,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM schedule_items WHERE user_id=?",(uid_a,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM courses WHERE id=?",(cid_b,)).fetchone()[0]==1
        assert conn.execute("SELECT COUNT(*) FROM events WHERE user_id=?",(uid_b,)).fetchone()[0]==1

    raw_bytes=db_path.read_bytes()
    assert b"Artificial Intelligence" not in raw_bytes

    new_cid=curr.add_from_template(uid_a,"Artificial Intelligence")
    rows=ana.mastery_by_topic(uid_a,new_cid)
    assert rows and all(int(r["attempts"])==0 for r in rows)
    assert ana.streak_days(uid_a)==0
    assert prac.next_question(uid_a,new_cid,seed=1) is not None

def test_delete_account_purges_all_rows_raw_bytes_and_preserves_triggers(tmp_path:Path)->None:
    """Deleting an account removes all user data and raw bytes while preserving events triggers."""
    db_path=tmp_path/"purge_user.db"
    auth,_curr,_prac,_plan,_ana,uid_a,_cid_a,uid_b,cid_b=_setup_two_users(db_path)

    auth.delete_account(uid_a,"Pass12345")

    with get_connection(db_path) as conn:
        for table in ("schedule_items","mastery_state","events"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?",(uid_a,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM courses WHERE user_id=?",(uid_a,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM users WHERE id=?",(uid_a,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM users WHERE id=?",(uid_b,)).fetchone()[0]==1
        assert conn.execute("SELECT COUNT(*) FROM courses WHERE id=?",(cid_b,)).fetchone()[0]==1
        trigs=conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='events'").fetchall()
        assert len(trigs)>=2
        try:
            conn.execute("DELETE FROM events WHERE user_id=?",(uid_b,))
            raised=False
        except DatabaseError:
            raised=True
        assert raised is True

    raw_bytes=db_path.read_bytes()
    assert b"purge_alice_99" not in raw_bytes
    assert b"Artificial Intelligence" not in raw_bytes
