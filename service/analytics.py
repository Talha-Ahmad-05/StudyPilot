"""Read-only analytics service for readiness, streaks, decay, and study trends."""

from datetime import date,datetime,timedelta,timezone
from engine.forgetting import effective_mastery
from pathlib import Path
from repository.store import list_events,list_mastery_states,list_schedule_items,list_topics
from service.practice import DEFAULT_BKT,DEFAULT_HALF_LIFE
from typing import Any

def _days_since(last_seen_iso:str|None,now:datetime)->float:
    """Return elapsed days since last_seen_iso or 0.0 when absent."""
    if not last_seen_iso:
        return 0.0
    dt=datetime.fromisoformat(last_seen_iso)
    if dt.tzinfo is None:
        dt=dt.replace(tzinfo=timezone.utc)
    return max(0.0,(now-dt).total_seconds()/86400.0)

class AnalyticsService:
    """Computes readiness scores, per-topic mastery, daily accuracy, streaks, and study minutes."""

    def __init__(self,db_path:Path|None=None)->None:
        """Bind analytics service to configured or custom SQLite database."""
        self._db_path=db_path

    def mastery_by_topic(self,user_id:int,course_id:int)->list[dict[str,Any]]:
        """Return raw p_known and retention-adjusted effective_mastery for every course topic."""
        topics=list_topics(course_id,db_path=self._db_path)
        ms_map=list_mastery_states(user_id,course_id,db_path=self._db_path)
        now=datetime.now(timezone.utc)
        rows:list[dict[str,Any]]=[]
        for t in topics:
            tid=int(t["id"])
            ms=ms_map.get(tid)
            if ms is None:
                pk=DEFAULT_BKT.p_init
                hl=DEFAULT_HALF_LIFE
                eff=pk
                attempts=0
                last_seen=None
            else:
                pk=float(ms["p_known"])
                hl=float(ms["half_life_days"])
                last_seen=ms["last_seen"]
                eff=effective_mastery(pk,_days_since(last_seen,now),hl)
                attempts=int(ms["attempts"])
            rows.append(
                {
                    "topic_id":tid,
                    "name":str(t["name"]),
                    "weight":float(t["weight"]),
                    "p_known":pk,
                    "effective_mastery":eff,
                    "half_life_days":hl,
                    "attempts":attempts,
                    "last_seen":last_seen,
                }
            )
        return rows

    def readiness(self,user_id:int,course_id:int)->float:
        """Compute exam-weight-weighted average effective mastery across course topics."""
        rows=self.mastery_by_topic(user_id,course_id)
        if not rows:
            return 0.0
        total_w=sum(max(0.0,float(r["weight"])) for r in rows)
        if total_w<=0.0:
            return sum(float(r["effective_mastery"]) for r in rows)/len(rows)
        return sum(float(r["effective_mastery"])*float(r["weight"]) for r in rows)/total_w

    def accuracy_over_time(self,user_id:int,course_id:int|None=None)->list[dict[str,Any]]:
        """Aggregate daily practice attempts, correct count, and accuracy."""
        events=list_events(user_id,course_id=course_id,db_path=self._db_path)
        buckets:dict[str,list[int]]={}
        for ev in events:
            day_key=str(ev["ts"])[:10]
            stat=buckets.setdefault(day_key,[0,0])
            stat[0]+=1
            stat[1]+=int(ev["correct"])
        return [
            {
                "date":day_key,
                "attempts":att,
                "correct":corr,
                "accuracy":(corr/att) if att>0 else 0.0,
            }
            for day_key,(att,corr) in sorted(buckets.items())
        ]

    def streak_days(self,user_id:int)->int:
        """Count consecutive calendar days with practice ending today or yesterday."""
        events=list_events(user_id,db_path=self._db_path)
        if not events:
            return 0
        active_dates={date.fromisoformat(str(ev["ts"])[:10]) for ev in events}
        cursor=datetime.now(timezone.utc).date()
        if cursor not in active_dates:
            cursor=cursor-timedelta(days=1)
        streak=0
        while cursor in active_dates:
            streak+=1
            cursor=cursor-timedelta(days=1)
        return streak

    def weakest_topics(self,user_id:int,course_id:int,n:int=5)->list[dict[str,Any]]:
        """Return the n weakest topics sorted by effective mastery ascending then higher weight."""
        rows=self.mastery_by_topic(user_id,course_id)
        ranked=sorted(rows,key=lambda r:(float(r["effective_mastery"]),-float(r["weight"]),int(r["topic_id"])))
        return ranked[:max(0,int(n))]

    def study_minutes_by_day(self,user_id:int,course_id:int|None=None)->list[dict[str,Any]]:
        """Summarize scheduled, completed, and practiced minutes grouped by date."""
        items=list_schedule_items(user_id,course_id=course_id,db_path=self._db_path)
        events=list_events(user_id,course_id=course_id,db_path=self._db_path)
        by_day:dict[str,dict[str,float]]={}
        for it in items:
            day_key=str(it["plan_date"])[:10]
            slot=by_day.setdefault(day_key,{"scheduled":0.0,"completed":0.0,"practiced_ms":0.0})
            mins=float(it["minutes"])
            slot["scheduled"]+=mins
            if str(it["status"])=="done":
                slot["completed"]+=mins
        for ev in events:
            day_key=str(ev["ts"])[:10]
            slot=by_day.setdefault(day_key,{"scheduled":0.0,"completed":0.0,"practiced_ms":0.0})
            slot["practiced_ms"]+=float(ev["response_ms"] or 0)

        return [
            {
                "date":day_key,
                "scheduled_minutes":int(round(vals["scheduled"])),
                "completed_minutes":int(round(vals["completed"])),
                "practiced_minutes":round(vals["practiced_ms"]/60000.0,2),
            }
            for day_key,vals in sorted(by_day.items())
        ]
