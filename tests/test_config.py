"""Tests for application config constants, directories, and rotating logger."""

from config import APP_NAME,APP_VERSION,BACKUPS_DIR,DATA_DIR,DB_PATH,ensure_dirs,get_logger,ICON_PATH,ICONS_DIR,LOG_BACKUP_COUNT,LOG_MAX_BYTES,LOGS_DIR,MODELS_DIR,REPORTS_DIR,ROOT_DIR
from logging.handlers import RotatingFileHandler

def test_constants_and_paths()->None:
    """Verify required path constants and metadata values."""
    assert APP_NAME=="StudyPilot"
    assert APP_VERSION=="0.1.0"
    assert ROOT_DIR.is_dir()
    assert ICONS_DIR.parent==ROOT_DIR/"assets"
    assert ICON_PATH.name=="Icon.ico"
    assert ICON_PATH.is_file()
    assert DB_PATH.parent==DATA_DIR
    assert BACKUPS_DIR.parent==DATA_DIR
    assert LOGS_DIR.parent==DATA_DIR
    assert MODELS_DIR.parent==DATA_DIR
    assert REPORTS_DIR.parent==DATA_DIR

def test_ensure_dirs_creates_runtime_folders()->None:
    """Verify ensure_dirs creates every runtime folder idempotently."""
    ensure_dirs()
    for folder in (DATA_DIR,BACKUPS_DIR,LOGS_DIR,MODELS_DIR,REPORTS_DIR):
        assert folder.is_dir()
    ensure_dirs()
    assert DATA_DIR.is_dir()

def test_logger_uses_rotating_file_handler_only()->None:
    """Verify logger writes solely to a 256 KB x 2 rotating log file."""
    logger=get_logger("pytest_check")
    assert logger.propagate is False
    assert len(logger.handlers)==1
    handler=logger.handlers[0]
    assert isinstance(handler,RotatingFileHandler)
    assert handler.maxBytes==256*1024==LOG_MAX_BYTES
    assert handler.backupCount==2==LOG_BACKUP_COUNT
    assert get_logger("pytest_check") is logger
