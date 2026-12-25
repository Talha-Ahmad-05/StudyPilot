# Application paths, constants and safe single-handler rotating file logger

from logging import Formatter,getLogger,handlers,INFO,shutdown
from pathlib import Path
from sys import modules
from time import monotonic

# Preventing logging module from writing tracebacks to sys.stderr on handler errors
setattr(modules["logging"],"raiseExceptions",False)

APP_NAME="StudyPilot"
APP_SUBTITLE="ADAPTIVE EXAM-PREPARATION PLANNER"
APP_VERSION="0.1.0"
APP_DESCRIPTION="Offline adaptive exam-preparation planner using probabilistic knowledge tracing"

ROOT_DIR=Path(__file__).resolve().parent
ASSETS_DIR=ROOT_DIR/"assets"
ICONS_DIR=ASSETS_DIR/"icons"
ICON_PATH=ICONS_DIR/"Icon.ico"

DATA_DIR=ROOT_DIR/"data"
DB_PATH=DATA_DIR/"studypilot.db"
BACKUPS_DIR=DATA_DIR/"backups"
LOGS_DIR=DATA_DIR/"logs"
MODELS_DIR=DATA_DIR/"models"
REPORTS_DIR=DATA_DIR/"reports"
SETTINGS_PATH=DATA_DIR/"user_settings.json"

LOG_FILE=LOGS_DIR/"studypilot.log"
LOG_MAX_BYTES=256*1024
LOG_BACKUP_COUNT=2

_LOG_FORMAT="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_INITIALIZED_LOGGERS:set[str]=set()
_FILE_HANDLERS:dict[str,handlers.RotatingFileHandler]={}
_ACTIVE_LOG_FILE:Path=LOG_FILE

class SafeRotatingFileHandler(handlers.RotatingFileHandler):
    # UTF-8 rotating file handler that tolerates Windows file locks without raising or printing

    def __init__(self,filename:Path|str,maxBytes:int=LOG_MAX_BYTES,backupCount:int=LOG_BACKUP_COUNT,encoding:str="utf-8",retry_cooldown:float=60.0,):
        # Initializing rotating handler with a rollover retry cooldown on lock errors
        super().__init__(filename,maxBytes=maxBytes,backupCount=backupCount,encoding=encoding)
        self._retry_cooldown=float(retry_cooldown)
        self._last_rollover_fail=0.0

    def doRollover(self):
        # Rotating log file, skipping gracefully for 60 s if another handle locks the file
        now=monotonic()
        if self._last_rollover_fail>0.0 and (now-self._last_rollover_fail)<self._retry_cooldown:
            if self.stream is None:
                try:
                    self.stream=self._open()
                except OSError:
                    self.stream=None
            return
        try:
            super().doRollover()
            self._last_rollover_fail=0.0
        except (PermissionError,OSError):
            self._last_rollover_fail=now
            if self.stream is not None:
                try:
                    self.stream.close()
                except OSError:
                    pass
                self.stream=None
            try:
                self.stream=self._open()
            except OSError:
                self.stream=None

    def handleError(self,record:object):
        # Suppressing logging error output to keep terminal clean
        return

def ensure_dirs():
    # Creating runtime data directories lazily
    for folder in (DATA_DIR,BACKUPS_DIR,LOGS_DIR,MODELS_DIR,REPORTS_DIR):
        folder.mkdir(parents=True,exist_ok=True)

def set_log_dir(log_dir:Path|None):
    # Overriding active log directory (e.g. temp dir for --smoke) or restoring default
    global _ACTIVE_LOG_FILE
    close_logging()
    _ACTIVE_LOG_FILE=(log_dir/"studypilot.log") if log_dir is not None else LOG_FILE
    return _ACTIVE_LOG_FILE

def _get_or_create_handler(target:Path):
    # Returning the single shared SafeRotatingFileHandler for target path
    target.parent.mkdir(parents=True,exist_ok=True)
    key=str(target.resolve())
    existing=_FILE_HANDLERS.get(key)
    if existing is not None:
        return existing

    handler=SafeRotatingFileHandler(target,maxBytes=LOG_MAX_BYTES,backupCount=LOG_BACKUP_COUNT,encoding="utf-8",)
    handler.setFormatter(Formatter(_LOG_FORMAT))
    _FILE_HANDLERS[key]=handler
    return handler

def get_logger(name:str,log_file:Path|None=None):
    # Returning a named logger sharing the single rotating file handler for the target path
    logger=getLogger(f"studypilot.{name}")
    target=Path(log_file) if log_file is not None else _ACTIVE_LOG_FILE
    handler=_get_or_create_handler(target)
    logger.setLevel(INFO)
    logger.propagate=False
    for h in list(logger.handlers):
        if h is not handler:
            logger.removeHandler(h)
    if handler not in logger.handlers:
        logger.addHandler(handler)
    _INITIALIZED_LOGGERS.add(name)
    return logger

def close_logging():
    # Flushing & closing all rotating file handlers & shutting down logging cleanly
    for name in list(_INITIALIZED_LOGGERS):
        logger=getLogger(f"studypilot.{name}")
        for h in list(logger.handlers):
            try:
                h.flush()
            except Exception:
                pass
            try:
                h.close()
            except Exception:
                pass
            logger.removeHandler(h)
    for h in list(_FILE_HANDLERS.values()):
        try:
            h.flush()
        except Exception:
            pass
        try:
            h.close()
        except Exception:
            pass
    _FILE_HANDLERS.clear()
    _INITIALIZED_LOGGERS.clear()
    shutdown()