"""Adaptive question selection and transactional answer submission service."""

from dataclasses import dataclass
from datetime import datetime,timezone
from engine.bkt import update as bkt_update
from engine.forgetting import effective_mastery,update_half_life
from engine.graph import PrereqGraph
from engine.models import BktParams
from engine.selector import choose_difficulty,ThompsonSelector
from json import loads
from pathlib import Path
from repository.database import get_connection
from repository.store import get_mastery_state_conn,get_question_conn,get_recent_question_ids,get_topic_event_stats,insert_event_conn,list_mastery_states,list_prerequisite_edges,list_questions_for_topics,list_topics,upsert_mastery_state_conn,utc_now_iso
from service.exceptions import ValidationError

DEFAULT_BKT=BktParams(p_init=0.2,p_learn=0.15,p_guess=0.2,p_slip=0.1)
DEFAULT_HALF_LIFE=3.0

@dataclass(frozen=True)
class QuestionPrompt:
    """Question payload delivered to an interactive practice session."""

    id:int
    topic_id:int
    topic_name:str
    stem:str
    options:tuple[str,...]
    correct_index:int
    difficulty:float
    explanation:str

@dataclass(frozen=True)
class SubmitResult:
    """Outcome of submitting a practice answer including mastery and half-life delta."""

    correct:bool
    correct_index:int
    explanation:str
    old_mastery:float
    new_mastery:float
    old_half_life:float
    new_half_life:float
    summary:str

def _elapsed_days(last_seen_iso:str|None,now:datetime|None=None)->float:
    """Compute elapsed days since last_seen_iso or return 0.0 when unseen."""
    if not last_seen_iso:
        return 0.0
    ref=now if now is not None else datetime.now(timezone.utc)
    seen=datetime.fromisoformat(last_seen_iso)
    if seen.tzinfo is None:
        seen=seen.replace(tzinfo=timezone.utc)
    return max(0.0,(ref-seen).total_seconds()/86400.0)

class PracticeService:
    """Selects adaptive questions via Thompson sampling and commits BKT updates atomically."""

    def __init__(self,db_path:Path|None=None,bkt_params:BktParams=DEFAULT_BKT)->None:
        """Initialize practice service against SQLite database and BKT parameters."""
        self._db_path=db_path
        self._params=bkt_params

    def next_question(
        self,
        user_id:int,
        course_id:int,
        seed:int|None=None,
    )->QuestionPrompt|None:
        """Pick an unlocked weak topic via Thompson sampling and match question difficulty."""
        topics=list_topics(course_id,db_path=self._db_path)
        if not topics:
            return None

        topic_names={int(t["id"]):str(t["name"]) for t in topics}
        weights={int(t["id"]):float(t["weight"]) for t in topics}
        mastery_rows=list_mastery_states(user_id,course_id,db_path=self._db_path)

        now=datetime.now(timezone.utc)
        p_known_map:dict[int,float]={}
        eff_map:dict[int,float]={}
        for tid in topic_names:
            ms=mastery_rows.get(tid)
            if ms is None:
                p_known_map[tid]=self._params.p_init
                eff_map[tid]=self._params.p_init
            else:
                pk=float(ms["p_known"])
                hl=float(ms["half_life_days"])
                days=_elapsed_days(ms["last_seen"],now)
                p_known_map[tid]=pk
                eff_map[tid]=effective_mastery(pk,days,hl)

        graph=PrereqGraph()
        for tid in topic_names:
            graph.add_topic(tid)
        for p_id,t_id in list_prerequisite_edges(course_id,db_path=self._db_path):
            if p_id in topic_names and t_id in topic_names:
                graph.add_edge(p_id,t_id)

        unlocked=graph.unlocked(eff_map,threshold=0.6)
        if not unlocked:
            unlocked=list(topic_names.keys())

        questions=list_questions_for_topics(list(topic_names.keys()),db_path=self._db_path)
        if not questions:
            return None

        by_topic:dict[int,list[dict]]={}
        for q in questions:
            tid=int(q["topic_id"])
            by_topic.setdefault(tid,[]).append(q)

        selectable=[tid for tid in unlocked if tid in by_topic]
        if not selectable:
            selectable=list(by_topic.keys())

        stats=get_topic_event_stats(user_id,course_id,db_path=self._db_path)
        selector=ThompsonSelector(seed=seed)
        chosen_tid=selector.select(selectable,eff_map,weights=weights,stats=stats)
        if chosen_tid is None:
            return None

        recent=set(get_recent_question_ids(user_id,limit=5,db_path=self._db_path))
        target_diff=choose_difficulty(p_known_map[chosen_tid],self._params)

        pool=[q for q in by_topic[chosen_tid] if int(q["id"]) not in recent]
        if not pool:
            pool=[q for tid in selectable for q in by_topic[tid] if int(q["id"]) not in recent]
        if not pool:
            pool=by_topic[chosen_tid]

        chosen_q=min(pool,key=lambda q:(abs(float(q["difficulty"])-target_diff),int(q["id"])))
        opts=tuple(str(o) for o in loads(str(chosen_q["options_json"])))
        q_tid=int(chosen_q["topic_id"])
        return QuestionPrompt(
            id=int(chosen_q["id"]),
            topic_id=q_tid,
            topic_name=topic_names.get(q_tid,str(chosen_q["topic_label"])),
            stem=str(chosen_q["stem"]),
            options=opts,
            correct_index=int(chosen_q["correct_index"]),
            difficulty=float(chosen_q["difficulty"]),
            explanation=str(chosen_q["explanation"] or ""),
        )

    def submit_answer(
        self,
        user_id:int,
        question_id:int,
        choice:int,
        confidence:float=0.5,
        response_ms:int=0,
        source:str="practice",
        ts:str|None=None,
    )->SubmitResult:
        """Record immutable answer event and update BKT/forgetting state in one transaction."""
        conf=max(0.0,min(1.0,float(confidence)))
        when=ts if ts is not None else utc_now_iso()

        with get_connection(self._db_path) as conn:
            q_row=get_question_conn(conn,question_id)
            if q_row is None or q_row["topic_id"] is None:
                raise ValidationError(f"Question {question_id} not found or unlinked.")
            opts=loads(str(q_row["options_json"]))
            if not 0<=int(choice)<len(opts):
                raise ValidationError(f"Choice {choice} out of bounds.")

            topic_id=int(q_row["topic_id"])
            correct_idx=int(q_row["correct_index"])
            correct=(int(choice)==correct_idx)
            expl=str(q_row["explanation"] or "")

            ms_row=get_mastery_state_conn(conn,user_id,topic_id)
            old_p=float(ms_row["p_known"]) if ms_row is not None else self._params.p_init
            old_hl=float(ms_row["half_life_days"]) if ms_row is not None else DEFAULT_HALF_LIFE
            attempts=int(ms_row["attempts"]) if ms_row is not None else 0

            new_p=bkt_update(old_p,correct,self._params)
            new_hl=update_half_life(old_hl,correct,conf)

            insert_event_conn(
                conn,
                user_id=user_id,
                topic_id=topic_id,
                question_id=question_id,
                correct=correct,
                confidence=conf,
                response_ms=response_ms,
                ts=when,
                source=source,
            )
            upsert_mastery_state_conn(
                conn,
                user_id=user_id,
                topic_id=topic_id,
                p_known=new_p,
                half_life_days=new_hl,
                last_seen=when,
                attempts=attempts+1,
            )

        verb="Correct" if correct else "Incorrect"
        summary=(
            f"{verb}. Mastery changed from {old_p:.2f} to {new_p:.2f}; "
            f"memory half-life moved from {old_hl:.1f} to {new_hl:.1f} days."
        )
        return SubmitResult(
            correct=correct,
            correct_index=correct_idx,
            explanation=expl,
            old_mastery=old_p,
            new_mastery=new_p,
            old_half_life=old_hl,
            new_half_life=new_hl,
            summary=summary,
        )
