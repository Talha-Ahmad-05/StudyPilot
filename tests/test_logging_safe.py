"""Tests for single-handler logging, safe rollover under locks, and shutdown release."""

from config import close_logging,get_logger,SafeRotatingFileHandler
from pathlib import Path
from typing import Any

def test_single_handler_per_path_and_safe_rollover_and_release(tmp_path:Path,capsys:Any)->None:
    """Verify shared handler, silent locked rollover, and clean file release on close_logging."""
    log_path=tmp_path/"test_app.log"
    close_logging()

    l1=get_logger("unit_a",log_file=log_path)
    l2=get_logger("unit_b",log_file=log_path)
    assert len(l1.handlers)==1
    assert len(l2.handlers)==1
    assert l1.handlers[0] is l2.handlers[0]
    handler=l1.handlers[0]
    assert isinstance(handler,SafeRotatingFileHandler)

    l1.info("First log line before lock")
    handler.flush()

    # Hold a second open handle to simulate Windows WinError 32 lock during rollover
    with log_path.open("a",encoding="utf-8"):
        handler.doRollover()
        l2.info("Line written after failed rollover")

    out,err=capsys.readouterr()
    assert out==""
    assert err==""
    assert handler._last_rollover_fail>0.0

    close_logging()
    renamed=tmp_path/"renamed_app.log"
    log_path.rename(renamed)
    assert renamed.is_file()
