"""SQLite repository queries for users, courses, topics, practice, and schedules."""

from datetime import datetime,timezone
from pathlib import Path
from repository.database import _resolve_path,get_connection
from sqlite3 import connect,Connection,Row
from typing import Any

def utc_now_iso()->str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def get_user_by_username(username:str,db_path:Path|None=None)->dict[str,Any]|None:
    """Return user record dictionary matching username or None."""
    with get_connection(db_path) as conn:
        row=conn.execute("SELECT * FROM users WHERE username=?",(username,)).fetchone()
        return dict(row) if row is not None else None

def get_user_by_id(user_id:int,db_path:Path|None=None)->dict[str,Any]|None:
    """Return user record dictionary matching user_id or None."""
    with get_connection(db_path) as conn:
        row=conn.execute("SELECT * FROM users WHERE id=?",(user_id,)).fetchone()
        return dict(row) if row is not None else None

def create_user(
    username:str,
    display_name:str,
    salt:str,
    password_hash:str,
    recovery_salt:str|None=None,
    recovery_hash:str|None=None,
    db_path:Path|None=None,
)->dict[str,Any]:
    """Insert a new user row and return the created record."""
    now=utc_now_iso()
    with get_connection(db_path) as conn:
        cur=conn.execute(
            """INSERT INTO users(username,display_name,salt,password_hash,recovery_salt,recovery_hash,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (username,display_name,salt,password_hash,recovery_salt,recovery_hash,now),
        )
        row=conn.execute("SELECT * FROM users WHERE id=?",(int(cur.lastrowid),)).fetchone()
        return dict(row)

def update_user_password(
    user_id:int,
    salt:str,
    password_hash:str,
    recovery_salt:str|None=None,
    recovery_hash:str|None=None,
    rotate_recovery:bool=False,
    db_path:Path|None=None,
)->None:
    """Update user password salt/hash and optionally rotate recovery code hash."""
    with get_connection(db_path) as conn:
        if rotate_recovery:
            conn.execute(
                "UPDATE users SET salt=?,password_hash=?,recovery_salt=?,recovery_hash=? WHERE id=?",
                (salt,password_hash,recovery_salt,recovery_hash,user_id),
            )
        else:
            conn.execute(
                "UPDATE users SET salt=?,password_hash=? WHERE id=?",
                (salt,password_hash,user_id),
            )

def update_user_recovery(
    user_id:int,
    recovery_salt:str,
    recovery_hash:str,
    db_path:Path|None=None,
)->None:
    """Persist salted PBKDF2 hash for user's recovery code."""
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE users SET recovery_salt=?,recovery_hash=? WHERE id=?",
            (recovery_salt,recovery_hash,user_id),
        )

def update_last_login(user_id:int,db_path:Path|None=None)->str:
    """Update last_login timestamp for user_id and return the ISO timestamp."""
    now=utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute("UPDATE users SET last_login=? WHERE id=?",(now,user_id))
    return now

def create_course(
    user_id:int,
    code:str,
    name:str,
    exam_date:str|None=None,
    db_path:Path|None=None,
)->int:
    """Insert a course row and return its ID."""
    now=utc_now_iso()
    with get_connection(db_path) as conn:
        cur=conn.execute(
            "INSERT INTO courses(user_id,code,name,exam_date,created_at) VALUES(?,?,?,?,?)",
            (user_id,code,name,exam_date,now),
        )
        return int(cur.lastrowid)

def get_course(course_id:int,db_path:Path|None=None)->dict[str,Any]|None:
    """Fetch a course row by ID."""
    with get_connection(db_path) as conn:
        row=conn.execute("SELECT * FROM courses WHERE id=?",(course_id,)).fetchone()
        return dict(row) if row is not None else None

def find_course_by_code(user_id:int,code:str,db_path:Path|None=None)->dict[str,Any]|None:
    """Find a user's course matching code."""
    with get_connection(db_path) as conn:
        row=conn.execute("SELECT * FROM courses WHERE user_id=? AND code=?",(user_id,code)).fetchone()
        return dict(row) if row is not None else None

def list_courses(user_id:int,db_path:Path|None=None)->list[dict[str,Any]]:
    """Return all courses owned by user_id ordered by ID."""
    with get_connection(db_path) as conn:
        rows=conn.execute("SELECT * FROM courses WHERE user_id=? ORDER BY id",(user_id,)).fetchall()
        return [dict(r) for r in rows]

def _drop_events_triggers(conn:Connection)->list[tuple[str,str]]:
    """Drop and return definitions of triggers on events inside a transaction."""
    rows=conn.execute(
        "SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name='events'"
    ).fetchall()
    saved:list[tuple[str,str]]=[]
    for row in rows:
        name=str(row["name"])
        sql=str(row["sql"] or "")
        safe=name.replace('"','""')
        conn.execute(f'DROP TRIGGER IF EXISTS "{safe}"')
        if sql:
            saved.append((name,sql))
    return saved

def _restore_events_triggers(conn:Connection,triggers:list[tuple[str,str]])->None:
    """Restore previously dropped triggers on events."""
    for _name,sql in triggers:
        conn.execute(sql)

def vacuum_and_checkpoint(db_path:Path|None=None)->None:
    """Checkpoint WAL and VACUUM database so deleted bytes are zeroed on disk."""
    target=_resolve_path(db_path)
    conn=connect(str(target),timeout=10.0,isolation_level=None)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()

def purge_course_data(course_id:int,db_path:Path|None=None)->bool:
    """Securely purge a course and all dependent rows in one transaction, then VACUUM."""
    deleted=False
    with get_connection(db_path) as conn:
        conn.execute("PRAGMA secure_delete=ON")
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        exists=conn.execute("SELECT 1 FROM courses WHERE id=?",(course_id,)).fetchone()
        if exists is None:
            return False
        triggers=_drop_events_triggers(conn)
        conn.execute(
            "DELETE FROM schedule_items WHERE topic_id IN (SELECT id FROM topics WHERE course_id=?)",
            (course_id,),
        )
        conn.execute(
            "DELETE FROM mastery_state WHERE topic_id IN (SELECT id FROM topics WHERE course_id=?)",
            (course_id,),
        )
        conn.execute(
            "DELETE FROM events WHERE topic_id IN (SELECT id FROM topics WHERE course_id=?)",
            (course_id,),
        )
        conn.execute(
            """DELETE FROM topic_prerequisites
               WHERE topic_id IN (SELECT id FROM topics WHERE course_id=?)
                  OR prereq_id IN (SELECT id FROM topics WHERE course_id=?)""",
            (course_id,course_id),
        )
        conn.execute(
            "DELETE FROM questions WHERE topic_id IN (SELECT id FROM topics WHERE course_id=?)",
            (course_id,),
        )
        conn.execute("DELETE FROM topics WHERE course_id=?",(course_id,))
        cur=conn.execute("DELETE FROM courses WHERE id=?",(course_id,))
        deleted=cur.rowcount>0
        _restore_events_triggers(conn,triggers)
    if deleted:
        vacuum_and_checkpoint(db_path)
    return deleted

def purge_user_data(user_id:int,db_path:Path|None=None)->bool:
    """Securely purge a user and all owned rows in one transaction, then VACUUM."""
    deleted=False
    with get_connection(db_path) as conn:
        conn.execute("PRAGMA secure_delete=ON")
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        triggers=_drop_events_triggers(conn)
        conn.execute("DELETE FROM schedule_items WHERE user_id=?",(user_id,))
        conn.execute("DELETE FROM mastery_state WHERE user_id=?",(user_id,))
        conn.execute("DELETE FROM events WHERE user_id=?",(user_id,))
        conn.execute(
            """DELETE FROM topic_prerequisites
               WHERE topic_id IN (SELECT id FROM topics WHERE course_id IN (SELECT id FROM courses WHERE user_id=?))
                  OR prereq_id IN (SELECT id FROM topics WHERE course_id IN (SELECT id FROM courses WHERE user_id=?))""",
            (user_id,user_id),
        )
        conn.execute(
            "DELETE FROM questions WHERE topic_id IN (SELECT id FROM topics WHERE course_id IN (SELECT id FROM courses WHERE user_id=?))",
            (user_id,),
        )
        conn.execute(
            "DELETE FROM topics WHERE course_id IN (SELECT id FROM courses WHERE user_id=?)",
            (user_id,),
        )
        conn.execute("DELETE FROM courses WHERE user_id=?",(user_id,))
        cur=conn.execute("DELETE FROM users WHERE id=?",(user_id,))
        deleted=cur.rowcount>0
        _restore_events_triggers(conn,triggers)
    if deleted:
        vacuum_and_checkpoint(db_path)
    return deleted

def delete_course(course_id:int,db_path:Path|None=None)->bool:
    """Delete a course and securely purge all topics, prerequisites, events, mastery, questions, and schedule."""
    return purge_course_data(course_id,db_path=db_path)

def add_topic(
    course_id:int,
    name:str,
    weight:float=1.0,
    parent_id:int|None=None,
    sort_order:int=0,
    db_path:Path|None=None,
)->int:
    """Insert a topic into a course and return its ID."""
    with get_connection(db_path) as conn:
        cur=conn.execute(
            "INSERT INTO topics(course_id,parent_id,name,weight,sort_order) VALUES(?,?,?,?,?)",
            (course_id,parent_id,name,float(weight),int(sort_order)),
        )
        return int(cur.lastrowid)

def get_topic(topic_id:int,db_path:Path|None=None)->dict[str,Any]|None:
    """Return a single topic row by ID."""
    with get_connection(db_path) as conn:
        row=conn.execute("SELECT * FROM topics WHERE id=?",(topic_id,)).fetchone()
        return dict(row) if row is not None else None

def list_topics(course_id:int,db_path:Path|None=None)->list[dict[str,Any]]:
    """Return topics for course_id ordered by sort_order then ID."""
    with get_connection(db_path) as conn:
        rows=conn.execute(
            "SELECT * FROM topics WHERE course_id=? ORDER BY sort_order,id",
            (course_id,),
        ).fetchall()
        return [dict(r) for r in rows]

def list_prerequisite_edges(course_id:int,db_path:Path|None=None)->list[tuple[int,int]]:
    """Return (prereq_id,topic_id) edges belonging to course_id."""
    with get_connection(db_path) as conn:
        rows=conn.execute(
            """SELECT tp.prereq_id,tp.topic_id
               FROM topic_prerequisites tp
               JOIN topics t ON t.id=tp.topic_id
               WHERE t.course_id=?""",
            (course_id,),
        ).fetchall()
        return [(int(r["prereq_id"]),int(r["topic_id"])) for r in rows]

def add_prerequisite_edge(topic_id:int,prereq_id:int,db_path:Path|None=None)->None:
    """Persist a prerequisite link idempotently."""
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO topic_prerequisites(topic_id,prereq_id) VALUES(?,?)",
            (topic_id,prereq_id),
        )

def list_mastery_states(user_id:int,course_id:int,db_path:Path|None=None)->dict[int,dict[str,Any]]:
    """Return mastery_state rows keyed by topic_id for a user and course."""
    with get_connection(db_path) as conn:
        rows=conn.execute(
            """SELECT ms.*
               FROM mastery_state ms
               JOIN topics t ON t.id=ms.topic_id
               WHERE ms.user_id=? AND t.course_id=?""",
            (user_id,course_id),
        ).fetchall()
        return {int(r["topic_id"]):dict(r) for r in rows}

def get_topic_event_stats(user_id:int,course_id:int,db_path:Path|None=None)->dict[int,tuple[int,int]]:
    """Return (hits,misses) per topic_id from logged events."""
    with get_connection(db_path) as conn:
        rows=conn.execute(
            """SELECT e.topic_id,
                      SUM(CASE WHEN e.correct=1 THEN 1 ELSE 0 END) AS hits,
                      SUM(CASE WHEN e.correct=0 THEN 1 ELSE 0 END) AS misses
               FROM events e
               JOIN topics t ON t.id=e.topic_id
               WHERE e.user_id=? AND t.course_id=?
               GROUP BY e.topic_id""",
            (user_id,course_id),
        ).fetchall()
        return {int(r["topic_id"]):(int(r["hits"] or 0),int(r["misses"] or 0)) for r in rows}

def get_recent_question_ids(user_id:int,limit:int=5,db_path:Path|None=None)->list[int]:
    """Return most recent non-null question IDs answered by user_id."""
    with get_connection(db_path) as conn:
        rows=conn.execute(
            """SELECT question_id FROM events
               WHERE user_id=? AND question_id IS NOT NULL
               ORDER BY id DESC LIMIT ?""",
            (user_id,limit),
        ).fetchall()
        return [int(r["question_id"]) for r in rows]

def list_questions_for_topics(topic_ids:list[int],db_path:Path|None=None)->list[dict[str,Any]]:
    """Return question rows matching topic_ids."""
    if not topic_ids:
        return []
    placeholders=",".join("?" for _ in topic_ids)
    with get_connection(db_path) as conn:
        rows=conn.execute(
            f"SELECT * FROM questions WHERE topic_id IN ({placeholders}) ORDER BY id",
            tuple(topic_ids),
        ).fetchall()
        return [dict(r) for r in rows]

def get_question_conn(conn:Connection,question_id:int)->Row|None:
    """Fetch a single question row inside an open transaction."""
    return conn.execute("SELECT * FROM questions WHERE id=?",(question_id,)).fetchone()

def replace_course_schedule(
    user_id:int,
    course_id:int,
    items:list[tuple[int,str,int]],
    db_path:Path|None=None,
)->list[int]:
    """Replace pending schedule_items for user/course topics and insert new slots."""
    with get_connection(db_path) as conn:
        conn.execute(
            """DELETE FROM schedule_items
               WHERE user_id=? AND status='pending'
               AND topic_id IN (SELECT id FROM topics WHERE course_id=?)""",
            (user_id,course_id),
        )
        created_ids:list[int]=[]
        for topic_id,plan_date,minutes in items:
            cur=conn.execute(
                "INSERT INTO schedule_items(user_id,topic_id,plan_date,minutes,status) VALUES(?,?,?,?,?)",
                (user_id,topic_id,plan_date,minutes,"pending"),
            )
            created_ids.append(int(cur.lastrowid))
        return created_ids

def mark_schedule_item_done(item_id:int,db_path:Path|None=None)->bool:
    """Mark a scheduled item done and return True if updated."""
    with get_connection(db_path) as conn:
        cur=conn.execute("UPDATE schedule_items SET status='done' WHERE id=?",(item_id,))
        return cur.rowcount>0

def list_schedule_items(
    user_id:int,
    course_id:int|None=None,
    db_path:Path|None=None,
)->list[dict[str,Any]]:
    """Return schedule items joined with topic name ordered by plan_date and ID."""
    with get_connection(db_path) as conn:
        if course_id is not None:
            rows=conn.execute(
                """SELECT si.*,t.name AS topic_name
                   FROM schedule_items si
                   JOIN topics t ON t.id=si.topic_id
                   WHERE si.user_id=? AND t.course_id=?
                   ORDER BY si.plan_date,si.id""",
                (user_id,course_id),
            ).fetchall()
        else:
            rows=conn.execute(
                """SELECT si.*,t.name AS topic_name
                   FROM schedule_items si
                   JOIN topics t ON t.id=si.topic_id
                   WHERE si.user_id=?
                   ORDER BY si.plan_date,si.id""",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

def list_events(
    user_id:int,
    course_id:int|None=None,
    db_path:Path|None=None,
)->list[dict[str,Any]]:
    """Return logged events for analytics ordered chronologically."""
    with get_connection(db_path) as conn:
        if course_id is not None:
            rows=conn.execute(
                """SELECT e.*
                   FROM events e
                   JOIN topics t ON t.id=e.topic_id
                   WHERE e.user_id=? AND t.course_id=?
                   ORDER BY e.ts,e.id""",
                (user_id,course_id),
            ).fetchall()
        else:
            rows=conn.execute(
                "SELECT * FROM events WHERE user_id=? ORDER BY ts,id",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

def get_mastery_state_conn(conn:Connection,user_id:int,topic_id:int)->Row|None:
    """Fetch current mastery_state row inside an open transaction."""
    return conn.execute(
        "SELECT * FROM mastery_state WHERE user_id=? AND topic_id=?",
        (user_id,topic_id),
    ).fetchone()

def insert_event_conn(
    conn:Connection,
    user_id:int,
    topic_id:int,
    question_id:int|None,
    correct:bool,
    confidence:float,
    response_ms:int,
    ts:str,
    source:str="practice",
)->int:
    """Insert an immutable interaction event inside an open transaction."""
    cur=conn.execute(
        """INSERT INTO events(user_id,topic_id,question_id,correct,confidence,response_ms,ts,source)
           VALUES(?,?,?,?,?,?,?,?)""",
        (user_id,topic_id,question_id,1 if correct else 0,float(confidence),int(response_ms),ts,source),
    )
    return int(cur.lastrowid)

def upsert_mastery_state_conn(
    conn:Connection,
    user_id:int,
    topic_id:int,
    p_known:float,
    half_life_days:float,
    last_seen:str,
    attempts:int,
    model_version_id:int|None=None,
)->None:
    """Insert or update mastery_state for (user_id,topic_id) inside a transaction."""
    conn.execute(
        """INSERT INTO mastery_state(user_id,topic_id,p_known,half_life_days,last_seen,attempts,model_version_id)
           VALUES(?,?,?,?,?,?,?)
           ON CONFLICT(user_id,topic_id) DO UPDATE SET
               p_known=excluded.p_known,
               half_life_days=excluded.half_life_days,
               last_seen=excluded.last_seen,
               attempts=excluded.attempts,
               model_version_id=excluded.model_version_id""",
        (user_id,topic_id,float(p_known),float(half_life_days),last_seen,int(attempts),model_version_id),
    )

def delete_demo_events_conn(conn:Connection)->tuple[int,list[tuple[int,int]]]:
    """Delete only source='demo' events and return (deleted_count, affected (user_id,topic_id) pairs)."""
    affected_rows=conn.execute(
        "SELECT DISTINCT user_id,topic_id FROM events WHERE source='demo'"
    ).fetchall()
    pairs=[(int(r["user_id"]),int(r["topic_id"])) for r in affected_rows]
    cur=conn.execute("DELETE FROM events WHERE source='demo'")
    return (int(cur.rowcount),pairs)
