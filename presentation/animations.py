"""Shared after(16) Ticker, resize state tracker, and tracked after() scheduler."""

from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from tkinter import Misc,TclError

TICK_MS=16
MAX_CONCURRENT_TWEENS=12
RESIZE_SETTLE_MS=180

class AppState:
    """Tracks global UI responsiveness flags across resize and animations."""

    def __init__(self,animations_enabled:bool=True)->None:
        """Initialize application state."""
        self.animations_enabled=animations_enabled
        self.resizing=False
        self._resize_job:str|None=None

    def notify_resize(self,scheduler:"AfterScheduler",on_settled:Callable[[],None]|None=None)->None:
        """Mark UI as resizing and clear after 180 ms of inactivity."""
        self.resizing=True
        if self._resize_job is not None:
            scheduler.cancel(self._resize_job)
            self._resize_job=None

        def _finish()->None:
            self._resize_job=None
            self.resizing=False
            if on_settled is not None:
                on_settled()

        self._resize_job=scheduler.schedule(RESIZE_SETTLE_MS,_finish)

class AfterScheduler:
    """Tracks pending after() jobs so shutdown cancels every callback cleanly."""

    def __init__(self,root:Misc)->None:
        """Bind scheduler to a Tk root widget."""
        self._root=root
        self._ids:set[str]=set()
        self._stopped=False

    def schedule(self,delay_ms:int,callback:Callable[[],None])->str|None:
        """Schedule a callback and track its Tcl timer identifier."""
        if self._stopped:
            return None
        try:
            if not self._root.winfo_exists():
                return None
        except TclError:
            return None
        job_holder:list[str]=[]

        def _runner()->None:
            if job_holder:
                self._ids.discard(job_holder[0])
            if self._stopped:
                return
            try:
                if not self._root.winfo_exists():
                    return
            except TclError:
                return
            callback()

        try:
            job_id=self._root.after(max(0,delay_ms),_runner)
        except TclError:
            return None
        job_holder.append(job_id)
        self._ids.add(job_id)
        return job_id

    def schedule_idle(self,callback:Callable[[],None])->str|None:
        """Schedule an after_idle callback tracked for clean shutdown."""
        if self._stopped:
            return None
        try:
            if not self._root.winfo_exists():
                return None
        except TclError:
            return None
        job_holder:list[str]=[]

        def _runner()->None:
            if job_holder:
                self._ids.discard(job_holder[0])
            if self._stopped:
                return
            try:
                if not self._root.winfo_exists():
                    return
            except TclError:
                return
            callback()

        try:
            job_id=self._root.after_idle(_runner)
        except TclError:
            return None
        job_holder.append(job_id)
        self._ids.add(job_id)
        return job_id

    def cancel(self,job_id:str|None)->None:
        """Cancel a previously scheduled callback if still pending."""
        if not job_id:
            return
        self._ids.discard(job_id)
        try:
            self._root.after_cancel(job_id)
        except TclError:
            pass

    def cancel_all(self)->None:
        """Stop future scheduling and cancel all pending callbacks."""
        self._stopped=True
        pending=list(self._ids)
        self._ids.clear()
        for job_id in pending:
            try:
                self._root.after_cancel(job_id)
            except TclError:
                pass

def ease_out_cubic(t:float)->float:
    """Return cubic ease-out value for normalized progress t in [0,1]."""
    clamped=0.0 if t<0.0 else (1.0 if t>1.0 else t)
    inv=1.0-clamped
    return 1.0-(inv*inv*inv)

@dataclass
class _Tween:
    """Internal tween entry managed by Ticker."""

    handle:int
    start:float
    end:float
    duration_s:float
    started_at:float
    on_step:Callable[[float],None]
    on_done:Callable[[],None]|None

class Ticker:
    """Single shared after(16) loop driving all UI tweens with a 12-tween cap."""

    def __init__(self,root:Misc,state:AppState)->None:
        """Create shared animation ticker bound to root and AppState."""
        self._root=root
        self._state=state
        self._tweens:dict[int,_Tween]={}
        self._next_handle=1
        self._job_id:str|None=None
        self._stopped=False

    @property
    def active_count(self)->int:
        """Return number of currently running tweens."""
        return len(self._tweens)

    def start(
        self,
        start:float,
        end:float,
        duration_ms:int,
        on_step:Callable[[float],None],
        on_done:Callable[[],None]|None=None,
        replace_handle:int|None=None,
    )->int:
        """Start a tween on the shared loop or finish instantly when capped/resizing."""
        if replace_handle is not None:
            self.cancel(replace_handle)

        handle=self._next_handle
        self._next_handle+=1

        if (
            self._stopped
            or not self._state.animations_enabled
            or self._state.resizing
            or duration_ms<=0
            or len(self._tweens)>=MAX_CONCURRENT_TWEENS
        ):
            on_step(end)
            if on_done is not None:
                on_done()
            return handle

        self._tweens[handle]=_Tween(
            handle=handle,
            start=start,
            end=end,
            duration_s=duration_ms/1000.0,
            started_at=perf_counter(),
            on_step=on_step,
            on_done=on_done,
        )
        self._ensure_running()
        return handle

    def cancel(self,handle:int|None)->None:
        """Cancel a single tween by handle."""
        if handle is not None:
            self._tweens.pop(handle,None)

    def cancel_all(self)->None:
        """Stop the shared loop and clear every active tween."""
        self._stopped=True
        self._tweens.clear()
        if self._job_id is not None:
            try:
                self._root.after_cancel(self._job_id)
            except TclError:
                pass
            self._job_id=None

    def _ensure_running(self)->None:
        """Start the single after(16) loop when not already scheduled."""
        if self._job_id is not None or self._stopped:
            return
        try:
            if self._root.winfo_exists():
                self._job_id=self._root.after(TICK_MS,self._tick)
        except TclError:
            self._job_id=None

    def _tick(self)->None:
        """Advance every active tween once per frame."""
        self._job_id=None
        if self._stopped:
            return
        try:
            if not self._root.winfo_exists():
                self._tweens.clear()
                return
        except TclError:
            self._tweens.clear()
            return

        if not self._tweens:
            return

        now=perf_counter()
        finish_now=(not self._state.animations_enabled) or self._state.resizing
        completed:list[_Tween]=[]

        for tw in list(self._tweens.values()):
            if finish_now:
                tw.on_step(tw.end)
                completed.append(tw)
                continue
            elapsed=now-tw.started_at
            progress=1.0 if tw.duration_s<=0 else min(1.0,max(0.0,elapsed/tw.duration_s))
            val=tw.start+(tw.end-tw.start)*ease_out_cubic(progress)
            tw.on_step(val)
            if progress>=1.0:
                completed.append(tw)

        for tw in completed:
            self._tweens.pop(tw.handle,None)
            if tw.on_done is not None:
                tw.on_done()

        if self._tweens and not self._stopped:
            self._ensure_running()

def animate_value(
    scheduler:AfterScheduler|Ticker,
    start:float,
    end:float,
    duration_ms:int,
    on_step:Callable[[float],None],
    enabled:bool=True,
    steps:int=10,
    on_done:Callable[[],None]|None=None,
)->int|None:
    """Animate a float value via shared Ticker when given, else instant/fallback."""
    _unused=steps
    if not enabled or duration_ms<=0:
        on_step(end)
        if on_done is not None:
            on_done()
        return None
    if isinstance(scheduler,Ticker):
        return scheduler.start(start,end,duration_ms,on_step,on_done=on_done)
    on_step(end)
    if on_done is not None:
        on_done()
    return None
