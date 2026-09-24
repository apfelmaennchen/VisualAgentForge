# visual_agent_forge/backend/core/logger.py
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional


# The dashboard's log view parses this format (backend/services/log_service.py)
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logger(
    name: str = "vaf",
    log_level: int = logging.INFO,
    log_file: Optional[Path] = None,
    max_bytes: int = 10_000_000,  # 10 MB
    backup_count: int = 5,
) -> logging.Logger:
    """Configures and returns a structured logger instance. Called again
    with `log_file` (at startup), it adds the file to the console logger set
    up at import time; each handler is added once."""
    logger = logging.getLogger(name)
    logger.setLevel(log_level)
    log_format = logging.Formatter(fmt=LOG_FORMAT, datefmt=DATE_FORMAT)

    # Console Handler (stdout), once
    if not any(type(h) is logging.StreamHandler for h in logger.handlers):
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(log_format)
        logger.addHandler(console_handler)

    # Optional Rotating File Handler, once per file (the dashboard's log view reads it)
    file_names = {getattr(h, "baseFilename", None) for h in logger.handlers}
    if log_file and str(Path(log_file).resolve()) not in file_names:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            filename=log_file,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(log_format)
        logger.addHandler(file_handler)

    return logger


# Package-wide default logger instance
logger = setup_logger()