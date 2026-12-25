"""Tests for SQLite schema, migrations, constraints, and event immutability."""

from pathlib import Path
from pytest import raises
from repository.database import get_connection,get_database_status,get_overview_counts,get_schema_version,init_database,list_tables
from repository.schema import REQUIRED_TABLES,SCHEMA_VERSION
from sqlite3 import IntegrityError

def _seed_user_course_topic(db_path:Path)->tuple[int,int,int]:
    """Insert minimal user, course, and topic rows for constraint testing."""
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO users(username,display_name,salt,password_hash,created_at) VALUES(?,?,?,?,?)",
            ("student1","Student One","salt","hash","2026-01-01T00:00:00+00:00"),
        )
        uid=int(conn.execute("SELECT id FROM users WHERE username='student1'").fetchone()["id"])
        conn.execute(
            "INSERT INTO courses(user_id,code,name,exam_date,created_at) VALUES(?,?,?,?,?)",
            (uid,"CS272","Artificial Intelligence","2026-12-30","2026-01-01T00:00:00+00:00"),
        )
        cid=int(conn.execute("SELECT id FROM courses WHERE code='CS272'").fetchone()["id"])
        conn.execute(
            "INSERT INTO topics(course_id,parent_id,name,weight,sort_order) VALUES(?,?,?,?,?)",
            (cid,None,"Bayesian Networks",1.0,1),
        )
        tid=int(conn.execute("SELECT id FROM topics WHERE name='Bayesian Networks'").fetchone()["id"])
    return (uid,cid,tid)

def test_migrations_are_idempotent_and_create_all_tables(tmp_path:Path)->None:
    """Verify init_database creates all required tables and repeats safely."""
    db_file=tmp_path/"test.db"
    v1=init_database(db_file)
    v2=init_database(db_file)
    assert v1==SCHEMA_VERSION
    assert v2==SCHEMA_VERSION
    assert get_schema_version(db_file)==SCHEMA_VERSION
    assert set(REQUIRED_TABLES).issubset(list_tables(db_file))
    status_text,ok=get_database_status(db_file)
    assert ok is True
    assert "Ready" in status_text

def test_overview_counts_reflect_real_rows(tmp_path:Path)->None:
    """Verify overview counts start at zero and track inserted records."""
    db_file=tmp_path/"counts.db"
    init_database(db_file)
    assert get_overview_counts(db_file)=={"courses":0,"topics":0,"events":0}
    uid,_,tid=_seed_user_course_topic(db_file)
    with get_connection(db_file) as conn:
        conn.execute(
            "INSERT INTO events(user_id,topic_id,question_id,correct,confidence,response_ms,ts) VALUES(?,?,?,?,?,?,?)",
            (uid,tid,None,1,0.7,950,"2026-01-01T00:02:00+00:00"),
        )
    assert get_overview_counts(db_file)=={"courses":1,"topics":1,"events":1}

def test_events_table_is_immutable(tmp_path:Path)->None:
    """Verify SQLite triggers block UPDATE and DELETE on events."""
    db_file=tmp_path/"immutable.db"
    init_database(db_file)
    uid,_,tid=_seed_user_course_topic(db_file)
    with get_connection(db_file) as conn:
        conn.execute(
            "INSERT INTO events(user_id,topic_id,question_id,correct,confidence,response_ms,ts) VALUES(?,?,?,?,?,?,?)",
            (uid,tid,None,1,0.9,1100,"2026-01-01T00:05:00+00:00"),
        )
        eid=int(conn.execute("SELECT id FROM events LIMIT 1").fetchone()["id"])
        with raises(IntegrityError,match="immutable"):
            conn.execute("UPDATE events SET correct=0 WHERE id=?",(eid,))
        with raises(IntegrityError,match="immutable"):
            conn.execute("DELETE FROM events WHERE id=?",(eid,))

def test_foreign_keys_and_no_self_prerequisites(tmp_path:Path)->None:
    """Verify FK enforcement and topic prerequisite self-link rejection."""
    db_file=tmp_path/"constraints.db"
    init_database(db_file)
    _,_,tid=_seed_user_course_topic(db_file)
    with get_connection(db_file) as conn:
        mode=str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        fk=int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
        assert mode=="wal"
        assert fk==1
        with raises(IntegrityError):
            conn.execute("INSERT INTO topic_prerequisites(topic_id,prereq_id) VALUES(?,?)",(tid,tid))
        with raises(IntegrityError):
            conn.execute(
                "INSERT INTO courses(user_id,code,name,exam_date,created_at) VALUES(?,?,?,?,?)",
                (9999,"XX","Invalid",None,"2026-01-01T00:00:00+00:00"),
            )
