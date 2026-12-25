"""Tests for salted PBKDF2 auth, recovery codes, password changes, lockout, and v3 migration."""

from pathlib import Path
from pytest import raises
from repository.database import get_connection,get_schema_version,init_database
from repository.schema import MIGRATION_V1,MIGRATION_V2,SCHEMA_VERSION
from repository.store import get_user_by_username
from service.auth import AuthService
from service.exceptions import AuthError,LockedError,ValidationError
from sqlite3 import connect,Error as SqliteError

def test_register_login_logout_salts_and_recovery_code(tmp_path:Path)->None:
    """Verify registration returns a one-time recovery code and stores only salted hashes."""
    db_file=tmp_path/"auth.db"
    init_database(db_file)
    auth=AuthService(db_path=db_file)

    r1=auth.register("alice_01","Alice One","Secret123")
    r2=auth.register("bob_02","Bob Two","Secret123")
    assert r1.username=="alice_01"
    assert len(r1.recovery_code)==19 and r1.recovery_code.count("-")==3
    assert all(ch not in r1.recovery_code for ch in ("0","O","1","I","L"))
    assert auth.current_user is None

    row1=get_user_by_username("alice_01",db_path=db_file)
    row2=get_user_by_username("bob_02",db_path=db_file)
    assert row1 is not None and row2 is not None
    assert row1["salt"]!=row2["salt"]
    assert row1["password_hash"]!=row2["password_hash"]
    assert "Secret123" not in str(row1)
    assert r1.recovery_code.replace("-","") not in str(row1)

    logged=auth.login("alice_01","Secret123")
    assert logged.id==r1.id
    assert auth.current_user==logged
    auth.logout()
    assert auth.current_user is None

def test_weak_inputs_unknown_user_and_lockout(tmp_path:Path)->None:
    """Verify validation, unknown-user error, attempts_left, and 5-failure lockout."""
    db_file=tmp_path/"lock.db"
    init_database(db_file)
    auth=AuthService(db_path=db_file,lock_threshold=5,lock_seconds=60.0)

    with raises(ValidationError):
        auth.register("ab","Too Short","ValidPass1")
    with raises(ValidationError):
        auth.register("bad-user!","Bad","ValidPass1")
    with raises(ValidationError):
        auth.register("good_user","Good","short1")
    with raises(ValidationError):
        auth.register("good_user","Good","NoDigitsHere")

    with raises(AuthError) as unk_exc:
        auth.login("nobody_99","ValidPass1")
    assert unk_exc.value.unknown_user is True

    auth.register("talha_55","Talha Ahmad","StudyPilot1")
    for idx in range(4):
        with raises(AuthError) as bad_exc:
            auth.login("talha_55","WrongPass9")
        assert bad_exc.value.attempts_left==4-idx

    with raises(LockedError):
        auth.login("talha_55","WrongPass9")
    with raises(LockedError):
        auth.login("talha_55","StudyPilot1")

def test_reset_password_change_password_and_reset_lockout(tmp_path:Path)->None:
    """Verify recovery reset rotates code, change_password checks old pw, and lockout shares counter."""
    db_file=tmp_path/"recovery.db"
    init_database(db_file)
    auth=AuthService(db_path=db_file,lock_threshold=5,lock_seconds=60.0)

    reg=auth.register("rec_user","Recovery User","Initial123")
    old_code=reg.recovery_code

    with raises(AuthError) as wrong_code_exc:
        auth.reset_password("rec_user","AAAA-BBBB-CCCC-DDDD","NewPass123")
    with raises(AuthError) as unknown_reset_exc:
        auth.reset_password("missing_user","AAAA-BBBB-CCCC-DDDD","NewPass123")
    assert str(wrong_code_exc.value)==str(unknown_reset_exc.value)

    # Case-insensitive and dash-tolerant verification
    mangled=old_code.replace("-","").lower()
    rotated_code=auth.reset_password("rec_user",mangled,"NewPass123")
    assert rotated_code!=old_code

    with raises(AuthError):
        auth.login("rec_user","Initial123")
    prof=auth.login("rec_user","NewPass123")
    assert prof.username=="rec_user"

    # Old code no longer works after rotation
    with raises(AuthError):
        auth.reset_password("rec_user",old_code,"Another123")

    # change_password verifies old password and rejects unchanged
    with raises(AuthError):
        auth.change_password(prof.id,"WrongOld1","Changed123")
    with raises(ValidationError):
        auth.change_password(prof.id,"NewPass123","NewPass123")
    auth.change_password(prof.id,"NewPass123","Changed123")
    auth.login("rec_user","Changed123")

    # Lockout applies to reset_password too
    auth.register("lock_reset","Lock Reset","StartPass1")
    for _ in range(4):
        with raises(AuthError):
            auth.reset_password("lock_reset","ZZZZ-ZZZZ-ZZZZ-ZZZZ","NextPass1")
    with raises(LockedError):
        auth.reset_password("lock_reset","ZZZZ-ZZZZ-ZZZZ-ZZZZ","NextPass1")

    # Demo has no recovery code
    auth.register("demo","Demo Student","Demo@1234")
    with raises(ValidationError):
        auth.reset_password("demo","AAAA-BBBB-CCCC-DDDD","DemoNew123")

def test_migration_v3_idempotent_preserves_existing_data(tmp_path:Path)->None:
    """Verify upgrading a v2 database with existing demo rows adds recovery columns intact."""
    db_file=tmp_path/"v2_upgrade.db"
    conn=connect(str(db_file))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_meta(version INTEGER PRIMARY KEY,applied_at TEXT NOT NULL)")
        for stmt in MIGRATION_V1:
            conn.execute(stmt)
        for stmt in MIGRATION_V2:
            conn.execute(stmt)
        conn.execute("INSERT INTO schema_meta(version,applied_at) VALUES(2,'2026-01-01T00:00:00+00:00')")
        conn.execute(
            "INSERT INTO users(username,display_name,salt,password_hash,created_at) VALUES(?,?,?,?,?)",
            ("demo","Demo Student","s1","h1","2026-01-01T00:00:00+00:00"),
        )
        conn.commit()
    finally:
        conn.close()

    ver=init_database(db_file)
    assert ver==SCHEMA_VERSION
    assert get_schema_version(db_file)==SCHEMA_VERSION
    assert init_database(db_file)==SCHEMA_VERSION

    row=get_user_by_username("demo",db_path=db_file)
    assert row is not None
    assert row["display_name"]=="Demo Student"
    assert row["recovery_salt"] is None
    assert row["recovery_hash"] is None

    auth=AuthService(db_path=db_file)
    assert auth.has_recovery_code(int(row["id"])) is False

def test_delete_account_atomic_triggers_and_rollback(tmp_path:Path)->None:
    """Verify delete_account removes only target user, restores triggers, rolls back on failure, and allows re-registration."""
    db_file=tmp_path/"delete_acc.db"
    init_database(db_file)
    auth=AuthService(db_path=db_file)

    u1=auth.register("alice_del","Alice Del","Secret123")
    u2=auth.register("bob_keep","Bob Keep","Secret123")
    demo=auth.register("demo","Demo Student","Demo@1234")

    with get_connection(db_file) as conn:
        c1=conn.execute(
            "INSERT INTO courses(user_id,code,name,created_at) VALUES(?,?,?,?)",
            (u1.id,"CS-101","Course One","2026-01-01T00:00:00+00:00"),
        ).lastrowid
        c2=conn.execute(
            "INSERT INTO courses(user_id,code,name,created_at) VALUES(?,?,?,?)",
            (u2.id,"CS-202","Course Two","2026-01-01T00:00:00+00:00"),
        ).lastrowid
        t1a=conn.execute("INSERT INTO topics(course_id,name,weight,sort_order) VALUES(?,?,?,?)",(c1,"T1a",5,1)).lastrowid
        t1b=conn.execute("INSERT INTO topics(course_id,name,weight,sort_order) VALUES(?,?,?,?)",(c1,"T1b",5,2)).lastrowid
        t2=conn.execute("INSERT INTO topics(course_id,name,weight,sort_order) VALUES(?,?,?,?)",(c2,"T2",5,1)).lastrowid
        conn.execute("INSERT INTO topic_prerequisites(topic_id,prereq_id) VALUES(?,?)",(t1b,t1a))
        conn.execute("INSERT INTO mastery_state(user_id,topic_id,p_known,half_life_days) VALUES(?,?,?,?)",(u1.id,t1a,0.7,4.0))
        conn.execute("INSERT INTO mastery_state(user_id,topic_id,p_known,half_life_days) VALUES(?,?,?,?)",(u2.id,t2,0.8,5.0))
        conn.execute("INSERT INTO schedule_items(user_id,topic_id,plan_date,minutes,status) VALUES(?,?,?,?,?)",(u1.id,t1a,"2026-01-02",30,"pending"))
        conn.execute("INSERT INTO schedule_items(user_id,topic_id,plan_date,minutes,status) VALUES(?,?,?,?,?)",(u2.id,t2,"2026-01-02",30,"pending"))
        conn.execute("INSERT INTO events(user_id,topic_id,correct,ts) VALUES(?,?,?,?)",(u1.id,t1a,1,"2026-01-01T01:00:00+00:00"))
        conn.execute("INSERT INTO events(user_id,topic_id,correct,ts) VALUES(?,?,?,?)",(u2.id,t2,1,"2026-01-01T01:00:00+00:00"))

    with raises(AuthError):
        auth.delete_account(demo.id,"Demo@1234")
    with raises(AuthError):
        auth.delete_account(u1.id,"WrongPass1")
    assert get_user_by_username("alice_del",db_path=db_file) is not None

    # Forced failure mid-deletion rolls back all rows and restores events triggers
    with get_connection(db_file) as conn:
        conn.execute(
            f"CREATE TRIGGER tmp_abort_user_del BEFORE DELETE ON users WHEN OLD.id={int(u1.id)} BEGIN SELECT RAISE(ABORT,'forced failure'); END"
        )
    with raises(SqliteError):
        auth.delete_account(u1.id,"Secret123")
    with get_connection(db_file) as conn:
        conn.execute("DROP TRIGGER IF EXISTS tmp_abort_user_del")
        assert conn.execute("SELECT COUNT(*) FROM events WHERE user_id=?",(u1.id,)).fetchone()[0]==1
        trigs={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='events'").fetchall()}
        assert {"trg_events_no_update","trg_events_no_delete"}.issubset(trigs)

    # Real deletion removes u1 completely and leaves u2 intact
    auth.login("alice_del","Secret123")
    auth.delete_account(u1.id,"Secret123")
    assert auth.current_user is None
    assert get_user_by_username("alice_del",db_path=db_file) is None

    with get_connection(db_file) as conn:
        for tbl in ("courses","events","mastery_state","schedule_items"):
            assert conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE user_id=?",(u1.id,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM topics WHERE course_id=?",(c1,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM users WHERE id=?",(u2.id,)).fetchone()[0]==1
        assert conn.execute("SELECT COUNT(*) FROM events WHERE user_id=?",(u2.id,)).fetchone()[0]==1
        trigs={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='events'").fetchall()}
        assert {"trg_events_no_update","trg_events_no_delete"}.issubset(trigs)

    with get_connection(db_file) as conn:
        with raises(SqliteError):
            conn.execute("UPDATE events SET correct=0 WHERE user_id=?",(u2.id,))
        with raises(SqliteError):
            conn.execute("DELETE FROM events WHERE user_id=?",(u2.id,))

    # Username can be re-registered after deletion
    r_again=auth.register("alice_del","Alice Again","Secret456")
    assert r_again.username=="alice_del"
