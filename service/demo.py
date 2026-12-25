"""Idempotent demo student provisioning and 14-day synthetic practice history."""

from datetime import datetime,timedelta,timezone
from engine.bkt import update as bkt_update
from engine.forgetting import update_half_life
from numpy.random import default_rng
from pathlib import Path
from repository.database import get_connection
from repository.store import delete_demo_events_conn,find_course_by_code,get_user_by_username,insert_event_conn,list_questions_for_topics,list_topics,upsert_mastery_state_conn
from service.auth import AuthService
from service.curriculum import CurriculumService
from service.planner import PlannerService
from service.practice import DEFAULT_BKT,DEFAULT_HALF_LIFE
from typing import Any

DEMO_USERNAME="demo"
DEMO_PASSWORD="Demo@1234"
DEMO_DISPLAY_NAME="Demo Student"

def create_demo_student(db_path:Path|None=None,seed:int=272)->dict[str,Any]:
    """Idempotently create user 'demo', seed Artificial Intelligence, and simulate ~150 answers over 14 days."""
    auth=AuthService(db_path=db_path)
    user=get_user_by_username(DEMO_USERNAME,db_path=db_path)
    if user is None:
        profile=auth.register(DEMO_USERNAME,DEMO_DISPLAY_NAME,DEMO_PASSWORD)
        user_id=profile.id
    else:
        user_id=int(user["id"])

    curriculum=CurriculumService(db_path=db_path)
    existing_course=find_course_by_code(user_id,"CS-272",db_path=db_path)
    if existing_course is not None:
        course_id=int(existing_course["id"])
    else:
        course_id=curriculum.add_from_template(user_id,"Artificial Intelligence")

    with get_connection(db_path) as conn:
        existing_demo=int(
            conn.execute(
                "SELECT COUNT(*) AS n FROM events WHERE user_id=? AND source='demo'",
                (user_id,),
            ).fetchone()["n"]
        )
    if existing_demo>0:
        return {"user_id":user_id,"course_id":course_id,"events_created":0,"total_demo_events":existing_demo}

    topics=list_topics(course_id,db_path=db_path)
    topic_ids=[int(t["id"]) for t in topics]
    questions=list_questions_for_topics(topic_ids,db_path=db_path)
    q_by_topic:dict[int,list[dict[str,Any]]]={}
    for q in questions:
        q_by_topic.setdefault(int(q["topic_id"]),[]).append(q)

    rng=default_rng(seed)
    true_skills={tid:float(0.30+0.60*(idx/max(1,len(topic_ids)-1))) for idx,tid in enumerate(topic_ids)}
    p_map={tid:DEFAULT_BKT.p_init for tid in topic_ids}
    hl_map={tid:DEFAULT_HALF_LIFE for tid in topic_ids}
    att_map={tid:0 for tid in topic_ids}
    last_ts_map:dict[int,str]={}

    now=datetime.now(timezone.utc)
    total_answers=150
    with get_connection(db_path) as conn:
        for step in range(total_answers):
            day_offset=13-int((step*14)//total_answers)
            tid=topic_ids[int(rng.integers(0,len(topic_ids)))]
            pool=q_by_topic.get(tid,[])
            q=pool[int(rng.integers(0,len(pool)))] if pool else None
            qid=int(q["id"]) if q is not None else None
            skill=true_skills[tid]
            correct=bool(rng.random()<skill)
            conf=float(min(0.95,max(0.2,skill+(0.15 if correct else -0.15))))
            resp_ms=int(rng.integers(2500,14000))
            ts_dt=(now-timedelta(days=day_offset,minutes=(total_answers-step)*3))
            ts_iso=ts_dt.isoformat(timespec="seconds")

            insert_event_conn(
                conn,
                user_id=user_id,
                topic_id=tid,
                question_id=qid,
                correct=correct,
                confidence=conf,
                response_ms=resp_ms,
                ts=ts_iso,
                source="demo",
            )
            p_map[tid]=bkt_update(p_map[tid],correct,DEFAULT_BKT)
            hl_map[tid]=update_half_life(hl_map[tid],correct,conf)
            att_map[tid]+=1
            last_ts_map[tid]=ts_iso

        for tid in topic_ids:
            if att_map[tid]>0:
                upsert_mastery_state_conn(
                    conn,
                    user_id=user_id,
                    topic_id=tid,
                    p_known=p_map[tid],
                    half_life_days=hl_map[tid],
                    last_seen=last_ts_map[tid],
                    attempts=att_map[tid],
                )

    PlannerService(db_path=db_path).build_plan(user_id,course_id,daily_minutes=120)
    return {"user_id":user_id,"course_id":course_id,"events_created":total_answers,"total_demo_events":total_answers}

def clear_demo_data(db_path:Path|None=None)->int:
    """Remove only source='demo' events and reconcile affected mastery_state rows."""
    with get_connection(db_path) as conn:
        deleted,affected=delete_demo_events_conn(conn)
        for uid,tid in affected:
            remaining=conn.execute(
                "SELECT correct,confidence,ts FROM events WHERE user_id=? AND topic_id=? ORDER BY ts,id",
                (uid,tid),
            ).fetchall()
            if not remaining:
                conn.execute("DELETE FROM mastery_state WHERE user_id=? AND topic_id=?",(uid,tid))
            else:
                p=DEFAULT_BKT.p_init
                hl=DEFAULT_HALF_LIFE
                for row in remaining:
                    corr=bool(row["correct"])
                    conf=float(row["confidence"] if row["confidence"] is not None else 0.5)
                    p=bkt_update(p,corr,DEFAULT_BKT)
                    hl=update_half_life(hl,corr,conf)
                upsert_mastery_state_conn(
                    conn,
                    user_id=uid,
                    topic_id=tid,
                    p_known=p,
                    half_life_days=hl,
                    last_seen=str(remaining[-1]["ts"]),
                    attempts=len(remaining),
                )
    return deleted
