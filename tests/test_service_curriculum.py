"""Tests for Course Library templates, duplicate guard, cycle rejection, and cascade delete."""

from pathlib import Path
from pytest import raises
from repository.database import get_connection,init_database
from service.auth import AuthService
from service.curriculum import CurriculumService
from service.exceptions import ValidationError

def test_course_library_templates_and_duplicate_rejection(tmp_path:Path)->None:
    """Verify listing all 6 templates, adding with '&'/spaces, duplicate refusal, and malformed rejection."""
    db_file=tmp_path/"curr.db"
    init_database(db_file)
    uid=AuthService(db_path=db_file).register("student_1","Student","Pass1234").id
    curr=CurriculumService(db_path=db_file)

    templates=curr.list_templates()
    assert len(templates)==6
    names={t["name"] for t in templates}
    assert "Artificial Intelligence" in names
    assert "Data Structures & Algorithms" in names

    cid=curr.add_from_template(uid,"Data Structures & Algorithms")
    topics=curr.list_topics(cid)
    assert len(topics)==17
    tree=curr.topic_tree(cid)
    assert len(tree)==17

    with raises(ValidationError):
        curr.add_from_template(uid,"Data Structures & Algorithms")

    bad_dir=tmp_path/"bad_bank"
    bad_dir.mkdir()
    (bad_dir/"broken.json").write_text("{bad json",encoding="utf-8")
    bad_curr=CurriculumService(db_path=db_file,bank_dir=bad_dir)
    assert bad_curr.list_templates()==[]
    with raises(ValidationError):
        bad_curr.add_from_template(uid,"broken")

def test_cycle_rejection_and_cascade_delete(tmp_path:Path)->None:
    """Verify prerequisite cycles are rejected and deleting a course cascades cleanly."""
    db_file=tmp_path/"cascade.db"
    init_database(db_file)
    uid=AuthService(db_path=db_file).register("student_2","Student","Pass1234").id
    curr=CurriculumService(db_path=db_file)

    cid=curr.create_course(uid,"AI-101","AI Intro")
    t1=curr.add_topic(cid,"Foundations",weight=3.0)
    t2=curr.add_topic(cid,"Search",weight=5.0)
    t3=curr.add_topic(cid,"A*",weight=7.0)
    curr.add_prerequisite(t2,t1)
    curr.add_prerequisite(t3,t2)

    with raises(ValidationError):
        curr.add_prerequisite(t1,t3)

    assert curr.delete_course(cid) is True
    assert curr.list_courses(uid)==[]
    assert curr.list_topics(cid)==[]
    with get_connection(db_file) as conn:
        rem=int(conn.execute("SELECT COUNT(*) AS n FROM topic_prerequisites").fetchone()["n"])
        assert rem==0
