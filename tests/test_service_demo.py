"""Tests for idempotent demo student generation and selective demo cleanup."""

from pathlib import Path
from repository.database import get_connection,init_database
from service.demo import clear_demo_data,create_demo_student
from service.practice import PracticeService

def test_demo_student_idempotent_and_selective_clear(tmp_path:Path)->None:
    """Verify demo simulation is idempotent and clear_demo_data removes only demo events."""
    db_file=tmp_path/"demo.db"
    init_database(db_file)

    first=create_demo_student(db_path=db_file,seed=272)
    second=create_demo_student(db_path=db_file,seed=272)
    assert first["user_id"]==second["user_id"]
    assert first["events_created"]==150
    assert second["events_created"]==0

    uid=int(first["user_id"])
    cid=int(first["course_id"])
    prac=PracticeService(db_path=db_file)
    prompt=prac.next_question(uid,cid,seed=5)
    assert prompt is not None
    prac.submit_answer(uid,prompt.id,prompt.correct_index,confidence=0.8,response_ms=2000,source="practice")

    deleted=clear_demo_data(db_path=db_file)
    assert deleted==150
    with get_connection(db_file) as conn:
        rem_demo=int(conn.execute("SELECT COUNT(*) AS n FROM events WHERE source='demo'").fetchone()["n"])
        rem_real=int(conn.execute("SELECT COUNT(*) AS n FROM events WHERE source='practice'").fetchone()["n"])
        assert rem_demo==0
        assert rem_real==1
