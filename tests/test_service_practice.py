"""Tests for adaptive practice selection, BKT updates, immutability, and rollback."""

from pathlib import Path
from pytest import MonkeyPatch,raises
from repository.database import get_connection,init_database
from service.auth import AuthService
from service.curriculum import CurriculumService
from service.practice import PracticeService
from sqlite3 import IntegrityError

def test_submit_answer_mastery_immutability_and_no_repeat_last5(tmp_path:Path)->None:
    """Verify mastery rises/falls, events stay immutable, and last 5 questions do not repeat."""
    db_file=tmp_path/"prac.db"
    init_database(db_file)
    uid=AuthService(db_path=db_file).register("prac_user","User","Pass1234").id
    cid=CurriculumService(db_path=db_file).add_from_template(uid,"Artificial Intelligence")
    prac=PracticeService(db_path=db_file)

    seen_ids:list[int]=[]
    for idx in range(5):
        prompt=prac.next_question(uid,cid,seed=10+idx)
        assert prompt is not None
        assert prompt.id not in seen_ids
        seen_ids.append(prompt.id)
        res=prac.submit_answer(uid,prompt.id,prompt.correct_index,confidence=0.9,response_ms=2200)
        assert res.correct is True
        assert res.new_mastery>res.old_mastery
        assert res.new_half_life>res.old_half_life
        assert len(res.summary)>0

    prompt6=prac.next_question(uid,cid,seed=99)
    assert prompt6 is not None
    assert prompt6.id not in seen_ids

    wrong_choice=(prompt6.correct_index+1)%4
    res_wrong=prac.submit_answer(uid,prompt6.id,wrong_choice,confidence=0.8,response_ms=3000)
    assert res_wrong.correct is False
    assert res_wrong.new_half_life<res_wrong.old_half_life

    with get_connection(db_file) as conn:
        eid=int(conn.execute("SELECT id FROM events LIMIT 1").fetchone()["id"])
        with raises(IntegrityError):
            conn.execute("UPDATE events SET correct=0 WHERE id=?",(eid,))
        with raises(IntegrityError):
            conn.execute("DELETE FROM events WHERE id=?",(eid,))

def test_failed_transaction_rolls_back_event_and_mastery(tmp_path:Path,monkeypatch:MonkeyPatch)->None:
    """Verify atomic rollback if mastery_state update fails after event insert."""
    db_file=tmp_path/"rollback.db"
    init_database(db_file)
    uid=AuthService(db_path=db_file).register("rb_user","RB User","Pass1234").id
    cid=CurriculumService(db_path=db_file).add_from_template(uid,"Artificial Intelligence")
    prac=PracticeService(db_path=db_file)
    prompt=prac.next_question(uid,cid,seed=3)
    assert prompt is not None

    def _boom(*_args,**_kwargs)->None:
        raise RuntimeError("simulated mastery write failure")

    monkeypatch.setattr("service.practice.upsert_mastery_state_conn",_boom)
    with raises(RuntimeError):
        prac.submit_answer(uid,prompt.id,prompt.correct_index,confidence=0.7,response_ms=1500)

    with get_connection(db_file) as conn:
        ev_n=int(conn.execute("SELECT COUNT(*) AS n FROM events WHERE user_id=?",(uid,)).fetchone()["n"])
        ms_n=int(conn.execute("SELECT COUNT(*) AS n FROM mastery_state WHERE user_id=?",(uid,)).fetchone()["n"])
        assert ev_n==0
        assert ms_n==0
