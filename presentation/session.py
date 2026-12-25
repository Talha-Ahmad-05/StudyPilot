"""Application session coordinator holding services, active user/course, and observers."""

from collections.abc import Callable
from pathlib import Path
from presentation.clock import format_date
from presentation.settings_store import get_last_course_id,load_settings,save_settings
from service.analytics import AnalyticsService
from service.auth import AuthService,RegisterResult,UserProfile
from service.curriculum import CurriculumService
from service.demo import create_demo_student
from service.planner import PlannerService
from service.practice import PracticeService
from typing import Any

SESSION_EVENTS=("login","logout","course_changed","data_changed")

class Session:
    """Coordinates service instances, user/course state, settings memory, and pub/sub events."""

    def __init__(self,db_path:Path|None=None)->None:
        """Initialize services and load remembered course ID."""
        self._db_path=db_path
        self.auth=AuthService(db_path=db_path)
        self.curriculum=CurriculumService(db_path=db_path)
        self.practice=PracticeService(db_path=db_path)
        self.planner=PlannerService(db_path=db_path)
        self.analytics=AnalyticsService(db_path=db_path)

        settings=load_settings()
        self._last_course_id=get_last_course_id(settings)
        self._current_course_id:int|None=None
        self._observers:dict[str,list[Callable[[Any],None]]]={ev:[] for ev in SESSION_EVENTS}

    @property
    def current_user(self)->UserProfile|None:
        """Return active authenticated user profile or None."""
        return self.auth.current_user

    @property
    def current_course_id(self)->int|None:
        """Return active course ID or None."""
        return self._current_course_id

    def subscribe(self,event:str,callback:Callable[[Any],None])->Callable[[],None]:
        """Register an observer for a session event and return an unsubscribe function."""
        if event not in self._observers:
            raise ValueError(f"Unknown session event: {event}")
        listeners=self._observers[event]
        if callback not in listeners:
            listeners.append(callback)

        def _unsubscribe()->None:
            if callback in listeners:
                listeners.remove(callback)

        return _unsubscribe

    def emit(self,event:str,payload:Any=None)->None:
        """Notify all observers subscribed to event."""
        if event not in self._observers:
            raise ValueError(f"Unknown session event: {event}")
        for cb in list(self._observers[event]):
            cb(payload)

    def _persist_course_pref(self)->None:
        """Persist last_course_id without ever storing usernames or passwords."""
        settings=load_settings()
        settings["last_course_id"]=self._current_course_id
        save_settings(settings)

    def _resolve_initial_course(self,user_id:int)->int|None:
        """Pick remembered course if still owned by user, else first available course."""
        courses=self.curriculum.list_courses(user_id)
        if not courses:
            return None
        ids=[int(c["id"]) for c in courses]
        if self._last_course_id in ids:
            return self._last_course_id
        return ids[0]

    def login(self,username:str,password:str)->UserProfile:
        """Sign in user, restore active course, and emit login/course_changed events."""
        profile=self.auth.login(username,password)
        self._current_course_id=self._resolve_initial_course(profile.id)
        self._last_course_id=self._current_course_id
        self._persist_course_pref()
        self.emit("login",profile)
        self.emit("course_changed",self._current_course_id)
        return profile

    def register_only(self,username:str,display_name:str,password:str)->RegisterResult:
        """Create account and return RegisterResult carrying the one-time recovery code."""
        return self.auth.register(username,display_name,password)

    def register_and_login(self,username:str,display_name:str,password:str)->RegisterResult:
        """Create account, sign in immediately, and return RegisterResult with recovery code."""
        res=self.auth.register(username,display_name,password)
        self.login(username,password)
        return res

    def reset_password(self,username:str,recovery_code:str,new_password:str)->str:
        """Reset password using recovery code and return the rotated code."""
        return self.auth.reset_password(username,recovery_code,new_password)

    def change_password(self,old_password:str,new_password:str)->None:
        """Change password for the currently signed-in user."""
        user=self.current_user
        if user is None:
            return
        self.auth.change_password(user.id,old_password,new_password)

    def regenerate_recovery_code(self,password:str)->str:
        """Generate or rotate recovery code for the currently signed-in user."""
        user=self.current_user
        if user is None:
            return ""
        return self.auth.regenerate_recovery_code(user.id,password)

    def has_recovery_code(self)->bool:
        """Return True if current user has a stored recovery code."""
        user=self.current_user
        return bool(user is not None and self.auth.has_recovery_code(user.id))

    def login_demo(self)->UserProfile:
        """Provision demo student idempotently and sign in as demo."""
        create_demo_student(db_path=self._db_path)
        return self.login("demo","Demo@1234")

    def logout(self)->None:
        """Sign out active user, clear course state, and emit logout."""
        self._current_course_id=None
        self._last_course_id=None
        self._persist_course_pref()
        self.auth.logout()
        self.emit("logout",None)

    def delete_account(self,password:str)->None:
        """Delete the signed-in user account and emit logout."""
        user=self.current_user
        if user is None:
            return
        self.auth.delete_account(user.id,password)
        self._current_course_id=None
        self._last_course_id=None
        self._persist_course_pref()
        self.emit("logout",None)

    def select_course(self,course_id:int|None)->None:
        """Switch active course, persist preference, and emit course_changed."""
        user=self.current_user
        if user is None:
            self._current_course_id=None
            return
        if course_id is not None:
            valid_ids={int(c["id"]) for c in self.curriculum.list_courses(user.id)}
            if course_id not in valid_ids:
                course_id=next(iter(valid_ids),None)
        self._current_course_id=course_id
        self._last_course_id=course_id
        self._persist_course_pref()
        self.emit("course_changed",course_id)

    def clear_current_course(self)->None:
        """Clear selected course preference and emit course_changed(None)."""
        self._current_course_id=None
        self._last_course_id=None
        self._persist_course_pref()
        self.emit("course_changed",None)

    def notify_data_changed(self)->None:
        """Re-validate selected course and emit data_changed to active views."""
        user=self.current_user
        if user is not None and self._current_course_id is not None:
            courses=self.curriculum.list_courses(user.id)
            valid_ids=[int(c["id"]) for c in courses]
            if self._current_course_id not in valid_ids:
                self._current_course_id=None
                self._last_course_id=None
                self._persist_course_pref()
                self.emit("course_changed",None)
        self.emit("data_changed",None)

    def current_course(self)->dict[str,Any]|None:
        """Return currently selected course dictionary or None."""
        user=self.current_user
        if user is None or self._current_course_id is None:
            return None
        for course in self.curriculum.list_courses(user.id):
            if int(course["id"])==self._current_course_id:
                return course
        return None

    def get_overview_counts(self)->dict[str,int]:
        """Return real course, topic, and practice attempt counts via services."""
        user=self.current_user
        if user is None:
            return {"courses":0,"topics":0,"events":0}
        courses=self.curriculum.list_courses(user.id)
        topic_count=sum(len(self.curriculum.list_topics(int(c["id"]))) for c in courses)
        acc_rows=self.analytics.accuracy_over_time(user.id)
        event_count=sum(int(r["attempts"]) for r in acc_rows)
        return {"courses":len(courses),"topics":topic_count,"events":event_count}

    def get_profile_stats(self)->dict[str,Any]:
        """Return summary statistics for the Profile overlay sheet."""
        user=self.current_user
        if user is None:
            return {"answers":0,"streak":0,"courses":0,"member_since":"-"}
        courses=self.curriculum.list_courses(user.id)
        acc_rows=self.analytics.accuracy_over_time(user.id)
        answers=sum(int(r["attempts"]) for r in acc_rows)
        streak=self.analytics.streak_days(user.id)
        return {
            "answers":answers,
            "streak":streak,
            "courses":len(courses),
            "member_since":format_date(user.created_at[:10]),
        }
