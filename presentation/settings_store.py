"""JSON persistence for user interface and study preferences."""

from config import get_logger,SETTINGS_PATH
from json import dump,JSONDecodeError,load
from pathlib import Path
from presentation.theme import DEFAULT_THEME,normalize_theme_mode
from typing import Any

_logger=get_logger("settings")

DEFAULT_DAILY_HOURS=3.0
DEFAULT_CONFIRM_EXIT=True
DEFAULT_TIME_FORMAT="12h"
TIME_FORMATS=("12h","24h")

DEFAULT_SETTINGS:dict[str,Any]={
    "theme_mode":DEFAULT_THEME,
    "animations_enabled":True,
    "sidebar_collapsed":False,
    "time_format":DEFAULT_TIME_FORMAT,
}

def clamp_study_hours(value:Any)->float:
    """Clamp daily study hours to [1.0,12.0] in 0.5-hour increments."""
    try:
        num=float(value)
    except (TypeError,ValueError):
        num=DEFAULT_DAILY_HOURS
    bounded=max(1.0,min(12.0,num))
    return round(bounded*2.0)/2.0

def get_daily_study_hours(settings:dict[str,Any])->float:
    """Return configured daily study hours with default fallback."""
    return clamp_study_hours(settings.get("daily_study_hours",DEFAULT_DAILY_HOURS))

def get_confirm_on_exit(settings:dict[str,Any])->bool:
    """Return configured exit confirmation preference."""
    return bool(settings.get("confirm_on_exit",DEFAULT_CONFIRM_EXIT))

def get_time_format(settings:dict[str,Any])->str:
    """Return configured clock format ('12h' or '24h')."""
    tf=settings.get("time_format",DEFAULT_TIME_FORMAT)
    return tf if tf in TIME_FORMATS else DEFAULT_TIME_FORMAT

def get_last_course_id(settings:dict[str,Any])->int|None:
    """Return last selected course ID or None."""
    val=settings.get("last_course_id")
    if val is None or isinstance(val,bool):
        return None
    try:
        num=int(val)
        return num if num>0 else None
    except (TypeError,ValueError):
        return None

def _sanitize(raw:dict[str,Any])->dict[str,Any]:
    """Coerce loaded preferences into valid typed values."""
    clean:dict[str,Any]={
        "theme_mode":normalize_theme_mode(str(raw.get("theme_mode",DEFAULT_THEME))),
        "animations_enabled":bool(raw.get("animations_enabled",True)),
        "sidebar_collapsed":bool(raw.get("sidebar_collapsed",False)),
    }
    if "daily_study_hours" in raw:
        clean["daily_study_hours"]=clamp_study_hours(raw["daily_study_hours"])
    if "confirm_on_exit" in raw:
        clean["confirm_on_exit"]=bool(raw["confirm_on_exit"])
    if "time_format" in raw:
        tf=raw["time_format"]
        clean["time_format"]=tf if tf in TIME_FORMATS else DEFAULT_TIME_FORMAT
    if "last_course_id" in raw:
        val=raw["last_course_id"]
        if val is None or isinstance(val,bool):
            clean["last_course_id"]=None
        else:
            try:
                num=int(val)
                clean["last_course_id"]=num if num>0 else None
            except (TypeError,ValueError):
                clean["last_course_id"]=None
    if "theme_v2_reset" in raw:
        clean["theme_v2_reset"]=bool(raw["theme_v2_reset"])
    return clean

def ensure_startup_theme_default(path:Path|None=None)->dict[str,Any]:
    """On first run of this build, reset any stored theme_mode back to Dark."""
    target=path if path is not None else SETTINGS_PATH
    raw:dict[str,Any]={}
    if target.is_file():
        try:
            with target.open("r",encoding="utf-8") as handle:
                loaded=load(handle)
            if isinstance(loaded,dict):
                raw=loaded
        except (OSError,JSONDecodeError):
            raw={}
    if not raw.get("theme_v2_reset"):
        clean=_sanitize(raw)
        clean["theme_mode"]=DEFAULT_THEME
        clean["theme_v2_reset"]=True
        save_settings(clean,target)
        return clean
    return load_settings(target)

def load_settings(path:Path|None=None)->dict[str,Any]:
    """Load user settings from disk, falling back to defaults."""
    target=path if path is not None else SETTINGS_PATH
    if not target.is_file():
        return dict(DEFAULT_SETTINGS)
    try:
        with target.open("r",encoding="utf-8") as handle:
            data=load(handle)
        if not isinstance(data,dict):
            return dict(DEFAULT_SETTINGS)
        return _sanitize(data)
    except (OSError,JSONDecodeError) as exc:
        _logger.warning("Failed reading settings %s: %s",target.name,exc)
        return dict(DEFAULT_SETTINGS)

def save_settings(settings:dict[str,Any],path:Path|None=None)->bool:
    """Write sanitized user settings atomically to JSON."""
    target=path if path is not None else SETTINGS_PATH
    clean=_sanitize(settings)
    try:
        target.parent.mkdir(parents=True,exist_ok=True)
        tmp=target.with_suffix(".tmp")
        with tmp.open("w",encoding="utf-8") as handle:
            dump(clean,handle,indent=2)
        tmp.replace(target)
        return True
    except OSError as exc:
        _logger.error("Failed saving settings %s: %s",target.name,exc)
        return False
