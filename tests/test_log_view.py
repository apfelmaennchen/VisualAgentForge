"""The dashboard's log view: the log file is written at startup and parsed
into entries (no browser)."""

import logging

from visual_agent_forge.backend.core.logger import setup_logger
from visual_agent_forge.backend.services import log_service
from visual_agent_forge.backend.services.log_service import parse, read_log

LOG = """2026-09-24 10:00:00 | INFO     | vaf | main.py:59 | Starting up
2026-09-24 10:00:01 | WARNING  | vaf | job_service.py:420 | Job 'job-1' cancelled
2026-09-24 10:00:02 | ERROR    | vaf | tools.py:12 | Tool failed
Traceback (most recent call last):
  File "x.py", line 1, in <module>
ValueError: boom
2026-09-24 10:00:03 | INFO     | vaf | knowledge.py:5 | Indexed 3 files
"""


def test_entries_with_tracebacks():
    entries = parse(LOG)
    assert [e.level for e in entries] == ["INFO", "WARNING", "ERROR", "INFO"]
    assert entries[2].message.endswith("ValueError: boom") and entries[2].source == "tools.py:12"


def test_level_filter_limit_and_missing_file(tmp_path):
    path = tmp_path / "vaf.log"
    assert read_log(path).entries == []
    path.write_text(LOG, encoding="utf-8")
    assert [e.message for e in read_log(path, level="WARNING").entries] == [
        "Job 'job-1' cancelled", parse(LOG)[2].message]
    assert [e.message for e in read_log(path, limit=1).entries] == ["Indexed 3 files"]
    assert len(read_log(path, contains="KNOWLEDGE").entries) == 1  # file names too, case ignored


def test_only_the_end_of_a_big_file_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(log_service, "TAIL_BYTES", 200)
    path = tmp_path / "vaf.log"
    path.write_text(LOG * 20, encoding="utf-8")
    entries = read_log(path, limit=1000).entries
    assert 0 < len(entries) < 20 and entries[-1].message == "Indexed 3 files"


def test_startup_adds_the_file_to_the_console_logger(tmp_path):
    path = tmp_path / "vaf.log"
    logger = setup_logger(name="vaf-test", log_file=None)
    setup_logger(name="vaf-test", log_file=path)
    setup_logger(name="vaf-test", log_file=path)  # once
    logger.warning("written to the file")
    handlers = [type(h).__name__ for h in logger.handlers]
    assert handlers.count("RotatingFileHandler") == 1 and handlers.count("StreamHandler") == 1
    for handler in logger.handlers:
        handler.flush()
    assert parse(path.read_text(encoding="utf-8"))[-1].message == "written to the file"
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logging.getLogger("vaf-test").handlers.clear()
