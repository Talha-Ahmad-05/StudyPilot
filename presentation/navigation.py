"""Navigation registry, command definitions, and central history-backed Router."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class NavItem:
    """Metadata describing a navigable application page."""

    key:str
    label:str
    rail_label:str
    icon_name:str
    shortcut:str
    breadcrumb:str
    subtitle:str

@dataclass(frozen=True)
class CommandEntry:
    """Action entry displayed inside the Ctrl+K Command Palette."""

    key:str
    label:str
    description:str
    icon_name:str
    shortcut:str
    category:str
    action:Callable[[],None]

NAV_ITEMS:tuple[NavItem,...]=(
    NavItem("home","Home","Home","home","Ctrl+1","StudyPilot  /  Home","Adaptive workspace overview"),
    NavItem("dashboard","Dashboard","Dash","dashboard","Ctrl+2","StudyPilot  /  Dashboard","Readiness score, streaks, and daily plan"),
    NavItem("curriculum","Curriculum","Courses","curriculum","Ctrl+3","StudyPilot  /  Curriculum","Courses, topics, exam dates, and prerequisites"),
    NavItem("practice","Practice","Practice","practice","Ctrl+4","StudyPilot  /  Practice","Timed quizzes with BKT belief updates"),
    NavItem("scheduler","Scheduler","Plan","scheduler","Ctrl+5","StudyPilot  /  Scheduler","Constraint-based weekly study calendar"),
    NavItem("analytics","Analytics","Stats","analytics","Ctrl+6","StudyPilot  /  Analytics","Mastery progression, decay curves, calibration"),
    NavItem("insights","Model Insights","Insights","insights","Ctrl+7","StudyPilot  /  Model Insights","BKT parameters, versions, and audit metrics"),
)

NAV_MAP:dict[str,NavItem]={item.key:item for item in NAV_ITEMS}
SHORTCUT_TO_KEY:dict[str,str]={str(idx):item.key for idx,item in enumerate(NAV_ITEMS,start=1)}

class Router:
    """Central router managing registered pages, cache, history, and leave guards."""

    def __init__(
        self,
        on_change:Callable[[str,Any],None]|None=None,
        before_leave:Callable[[Callable[[],None]],bool]|None=None,
    )->None:
        """Create router with change listener and optional leave guard."""
        self._factories:dict[str,Callable[[],Any]]={}
        self._cache:dict[str,Any]={}
        self._history:list[str]=[]
        self._cursor=-1
        self._on_change=on_change
        self._before_leave=before_leave

    def register(self,name:str,page_or_factory:Any)->None:
        """Register a page widget instance or lazy builder callable."""
        if callable(page_or_factory) and not hasattr(page_or_factory,"winfo_exists"):
            self._factories[name]=page_or_factory
        else:
            self._cache[name]=page_or_factory

    def _resolve_page(self,name:str)->Any:
        """Return cached page widget, invoking lazy factory on first visit."""
        if name in self._cache:
            return self._cache[name]
        factory=self._factories.get(name)
        if factory is None:
            raise KeyError(f"Unregistered route: {name}")
        page=factory()
        self._cache[name]=page
        return page

    @property
    def current_key(self)->str:
        """Return currently active route key or empty string."""
        if 0<=self._cursor<len(self._history):
            return self._history[self._cursor]
        return ""

    @property
    def current_page(self)->Any|None:
        """Return currently active page instance if instantiated."""
        key=self.current_key
        return self._cache.get(key) if key else None

    @property
    def pages(self)->dict[str,Any]:
        """Return mapping of currently instantiated cached pages."""
        return dict(self._cache)

    def can_back(self)->bool:
        """Return True when backward navigation history exists."""
        return self._cursor>0

    def can_forward(self)->bool:
        """Return True when forward navigation history exists."""
        return self._cursor>=0 and self._cursor<len(self._history)-1

    def reset_history(self)->None:
        """Clear navigation history stack on sign-out."""
        self._history.clear()
        self._cursor=-1

    def clear_cache(self)->None:
        """Dispose and remove all cached page instances on logout/account switch."""
        for page in list(self._cache.values()):
            host=getattr(page,"_scroll_host",None)
            try:
                page.dispose()
            except Exception:
                pass
            try:
                if host is not None and host.winfo_exists():
                    host.destroy()
                elif page.winfo_exists():
                    page.destroy()
            except Exception:
                pass
        self._cache.clear()
        self.reset_history()

    def _apply_show(self,name:str,record_history:bool)->Any:
        """Commit route transition and notify listener."""
        page=self._resolve_page(name)
        if record_history and self.current_key!=name:
            if self._cursor<len(self._history)-1:
                self._history=self._history[:self._cursor+1]
            self._history.append(name)
            if len(self._history)>40:
                drop=len(self._history)-40
                self._history=self._history[drop:]
            self._cursor=len(self._history)-1
        if self._on_change is not None:
            self._on_change(name,page)
        return page

    def show(self,name:str,record_history:bool=True)->Any:
        """Activate a registered route after checking any dirty-page guard."""
        if name not in self._cache and name not in self._factories:
            raise KeyError(f"Unknown route: {name}")
        if self.current_key and self.current_key!=name and self._before_leave is not None:
            if not self._before_leave(lambda:self._apply_show(name,record_history)):
                return self.current_page
        return self._apply_show(name,record_history)

    def _apply_back(self)->str:
        """Commit backward history step."""
        self._cursor-=1
        name=self._history[self._cursor]
        page=self._resolve_page(name)
        if self._on_change is not None:
            self._on_change(name,page)
        return name

    def back(self)->str:
        """Navigate one step backward in history after dirty-page guard."""
        if not self.can_back():
            return self.current_key
        if self._before_leave is not None:
            if not self._before_leave(lambda:self._apply_back()):
                return self.current_key
        return self._apply_back()

    def _apply_forward(self)->str:
        """Commit forward history step."""
        self._cursor+=1
        name=self._history[self._cursor]
        page=self._resolve_page(name)
        if self._on_change is not None:
            self._on_change(name,page)
        return name

    def forward(self)->str:
        """Navigate one step forward in history after dirty-page guard."""
        if not self.can_forward():
            return self.current_key
        if self._before_leave is not None:
            if not self._before_leave(lambda:self._apply_forward()):
                return self.current_key
        return self._apply_forward()

    def get_page(self,name:str)->Any|None:
        """Return cached page instance without navigating."""
        return self._cache.get(name)
