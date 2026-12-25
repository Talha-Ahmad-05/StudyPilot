"""Shared second-aligned clock service and unified date/time formatters."""

from collections.abc import Callable
from datetime import date,datetime
from presentation.animations import AfterScheduler
from typing import Any

def _parse_dt(value:Any)->datetime|None:
    """Parse date, datetime, or ISO string into a local datetime."""
    if value is None:
        return None
    if isinstance(value,datetime):
        return value
    if isinstance(value,date):
        return datetime(value.year,value.month,value.day)
    raw=str(value).strip()
    if not raw:
        return None
    clean=raw.rstrip("Z").split("+",1)[0]
    for fmt in ("%Y-%m-%d","%Y-%m-%dT%H:%M:%S.%f","%Y-%m-%dT%H:%M:%S","%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(clean,fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(clean)
    except ValueError:
        return None

def format_date(value:Any)->str:
    """Format a date/datetime/ISO string as '22 Dec 2026'."""
    dt=_parse_dt(value)
    if dt is None:
        return str(value) if value is not None else ""
    return f"{dt.day} {dt.strftime('%b %Y')}"

def format_short_date(value:Any)->str:
    """Format a date/datetime/ISO string as '22 Dec'."""
    dt=_parse_dt(value)
    if dt is None:
        return str(value) if value is not None else ""
    return f"{dt.day} {dt.strftime('%b')}"

def format_time(dt:datetime,time_format:str="12h",include_seconds:bool=False)->str:
    """Format time in 12-hour ('3:45 PM') or 24-hour ('15:45') style."""
    if time_format=="24h":
        return dt.strftime("%H:%M:%S" if include_seconds else "%H:%M")
    hour=dt.hour%12 or 12
    ampm="AM" if dt.hour<12 else "PM"
    if include_seconds:
        return f"{hour}:{dt.minute:02d}:{dt.second:02d} {ampm}"
    return f"{hour}:{dt.minute:02d} {ampm}"

def format_status_clock(dt:datetime,time_format:str="12h")->str:
    """Format status bar date/time as 'Tue, 22 Dec 2026  3:45:12 PM'."""
    return f"{dt.strftime('%a')}, {format_date(dt)}  {format_time(dt,time_format=time_format,include_seconds=True)}"

class ClockService:
    """Single second-aligned AfterScheduler clock with midnight rollover callbacks."""

    def __init__(self,scheduler:AfterScheduler,time_format:str="12h")->None:
        """Create clock service bound to AfterScheduler."""
        self._scheduler=scheduler
        self._time_format=time_format if time_format in ("12h","24h") else "12h"
        self._tick_cbs:list[Callable[[datetime,str],None]]=[]
        self._midnight_cbs:list[Callable[[date],None]]=[]
        self._job_id:str|None=None
        self._last_date:date=datetime.now().date()
        self._running=False

    @property
    def time_format(self)->str:
        """Return active clock format ('12h' or '24h')."""
        return self._time_format

    def set_time_format(self,time_format:str)->None:
        """Switch between '12h' and '24h' and emit an immediate refresh."""
        self._time_format=time_format if time_format in ("12h","24h") else "12h"
        self._emit_tick(datetime.now())

    def subscribe_tick(self,callback:Callable[[datetime,str],None])->Callable[[],None]:
        """Register callback(now, time_format) called every second."""
        self._tick_cbs.append(callback)
        return lambda:self._tick_cbs.remove(callback) if callback in self._tick_cbs else None

    def subscribe_midnight(self,callback:Callable[[date],None])->Callable[[],None]:
        """Register callback(new_date) called when local date rolls over."""
        self._midnight_cbs.append(callback)
        return lambda:self._midnight_cbs.remove(callback) if callback in self._midnight_cbs else None

    def start(self)->None:
        """Start second-aligned clock loop."""
        if self._running:
            return
        self._running=True
        now=datetime.now()
        self._last_date=now.date()
        self._emit_tick(now)
        self._schedule_next(now)

    def stop(self)->None:
        """Stop clock loop and cancel pending after() job."""
        self._running=False
        if self._job_id is not None:
            self._scheduler.cancel(self._job_id)
            self._job_id=None

    def _schedule_next(self,now:datetime)->None:
        """Schedule next tick aligned just after the next second boundary."""
        if not self._running:
            return
        delay_ms=max(60,1000-(now.microsecond//1000)+15)
        self._job_id=self._scheduler.schedule(delay_ms,self._on_tick)

    def _emit_tick(self,now:datetime)->None:
        """Notify tick subscribers."""
        for cb in list(self._tick_cbs):
            try:
                cb(now,self._time_format)
            except Exception:
                pass

    def _on_tick(self)->None:
        """Handle second boundary tick and detect midnight rollover."""
        self._job_id=None
        if not self._running:
            return
        now=datetime.now()
        today=now.date()
        if today!=self._last_date:
            self._last_date=today
            for cb in list(self._midnight_cbs):
                try:
                    cb(today)
                except Exception:
                    pass
        self._emit_tick(now)
        self._schedule_next(now)
