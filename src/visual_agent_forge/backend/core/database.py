# visual_agent_forge/backend/core/database.py
import json
from pathlib import Path
from typing import Any, Dict, Generator, Tuple, Union

from fastapi import Depends
import numpy as np
from sqlalchemy import Engine, create_engine, event, text, update
from sqlalchemy.orm import Session, sessionmaker
import sqlite_vec

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core.project_loader import (
    get_current_project,
    CurrentProject,
)
from visual_agent_forge.backend.models import Base, AgentJob
from visual_agent_forge.config import settings

# Global cache for database engines and session factories: { db_path: (engine, session_factory) }
_engine_cache: Dict[str, Tuple[Engine, sessionmaker]] = {}


@event.listens_for(Engine, "connect")
def load_sqlite_extensions(dbapi_connection, connection_record):
    """Global SQLite connection listener to apply PRAGMAs and load sqlite-vec."""
    # 1. Enable WAL mode and normal synchronous writing for concurrent performance
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()

    # 2. Automatically load sqlite-vec on every connection
    if hasattr(dbapi_connection, "enable_load_extension"):
        dbapi_connection.enable_load_extension(True)
        sqlite_vec.load(dbapi_connection)
        dbapi_connection.enable_load_extension(False)


def init_virtual_tables(
    db_session: Session,
    embedding_dim: int = settings.DEFAULT_EMBEDDINGS_DIM,
) -> None:
    """Initializes FTS5 and sqlite-vec virtual tables if they do not exist."""
    conn = db_session.connection()

    # Full-Text Search Table
    conn.execute(
        text("""
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            content, file_path, header_path, content_rowid=id
        )
    """)
    )

    # Vector Search Table (NO DROP TABLE)
    conn.execute(
        text(f"""
            CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks USING vec0(
                chunk_id INTEGER PRIMARY KEY, 
                embedding int8[{embedding_dim}],
                file_path TEXT
            )
        """)
    )


def _get_or_create_engine_and_factory(
    db_path: Union[str, Path],
) -> Tuple[Engine, sessionmaker]:
    """Retrieves or creates a cached Engine and sessionmaker for a project DB path."""
    db_str = str(db_path)

    if db_str not in _engine_cache:
        logger.info(f"Initializing database engine and schema for: {db_str}")
        Path(db_str).parent.mkdir(parents=True, exist_ok=True)

        engine = create_engine(
            f"sqlite:///{db_str}",
            connect_args={"check_same_thread": False, "timeout": 30},
        )

        # Create standard relational tables
        Base.metadata.create_all(bind=engine)
        _add_missing_columns(engine)

        factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

        # Initialize FTS & vector tables once on startup
        with factory() as session:
            init_virtual_tables(session)
            session.commit()

        _engine_cache[db_str] = (engine, factory)

    return _engine_cache[db_str]


# Columns added to existing tables after their first release. create_all()
# creates missing tables but never alters existing ones, so databases of
# older projects get these columns here: (table, column, SQL definition).
ADDED_COLUMNS: list[Tuple[str, str, str]] = [
    ("session_messages", "status", "VARCHAR NOT NULL DEFAULT 'completed'"),
]


def _add_missing_columns(engine: Engine) -> None:
    with engine.begin() as conn:
        for table, column, definition in ADDED_COLUMNS:
            existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
            if existing and column not in existing:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
                logger.info(f"Database migration: added column {table}.{column}.")


def get_db(
    project: CurrentProject,
) -> Generator[Session, None, None]:
    """FastAPI Dependency: Provides a scoped DB session using project context."""
    db_path = project.db_path
    if not db_path:
        raise ValueError("Project metadata is missing 'db_path'")

    _, session_factory = _get_or_create_engine_and_factory(db_path)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_session_by_path(db_path: Union[str, Path]) -> Session:
    """Helper for background workers outside the FastAPI HTTP request cycle."""
    _, session_factory = _get_or_create_engine_and_factory(db_path)
    return session_factory()


def quantize_to_int8(embedding: list[float] | np.ndarray) -> bytes:
    """Converts a Float32 embedding to a 1-byte Int8 byte-array for sqlite-vec."""
    arr = np.asarray(embedding, dtype=np.float32)
    scaled = np.clip(arr * 127.0, -128.0, 127.0)
    int8_arr = scaled.astype(np.int8)
    return int8_arr.tobytes()

def close_all_engines() -> None:
    """Disposes all cached SQLAlchemy engines and clears the cache."""
    for engine, _ in _engine_cache.values():
        engine.dispose()
    _engine_cache.clear()

def iter_all_project_db_paths() -> list[Path]:
    """Iterates over PROJECTS_JSON and collects all existing project database paths."""
    if not settings.PROJECTS_JSON.exists():
        logger.warning(f"PROJECTS_JSON does not exist at: {settings.PROJECTS_JSON}")
        return []

    try:
        with open(settings.PROJECTS_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as err:
        logger.error(f"Failed to read PROJECTS_JSON: {err}")
        return []

    projects: dict[str, dict[str, Any]] = data.get("projects", {})
    db_paths: list[Path] = []

    for proj_info in projects.values():
        raw_path = proj_info.get("path")
        if not raw_path:
            continue

        db_path = (
            Path(raw_path)
            / settings.FORGE_DIRNAME
            / settings.DB_DIRNAME
            / settings.DB_NAME
        )
        if db_path.exists():
            db_paths.append(db_path)

    return db_paths


def cleanup_orphaned_jobs_all_projects() -> int:
    """Iterates through all registered project DBs and marks orphaned running/started jobs as cancelled."""
    db_paths = iter_all_project_db_paths()
    if not db_paths:
        logger.info("No project databases found for startup cleanup.")
        return 0

    active_statuses = ["started", "running", "executing", "pending"]
    total_cleaned = 0

    for db_path in db_paths:
        try:
            session = get_session_by_path(db_path)
            with session:
                stmt = (
                    update(AgentJob)
                    .where(AgentJob.status.in_(active_statuses))
                    .values(
                        status="cancelled",
                        error_message="Job was cancelled due to backend restart or crash.",
                    )
                )
                result = session.execute(stmt)
                session.commit()

                cleaned_count = result.rowcount
                # Their turns stay in the history, with the steps saved so far
                from visual_agent_forge.backend.services.db_services import interrupt_running_messages

                interrupt_running_messages(session)
                if cleaned_count > 0:
                    logger.warning(
                        f"Cleaned up {cleaned_count} orphaned job(s) in project DB: {db_path.name}"
                    )
                    total_cleaned += cleaned_count
        except Exception as err:
            logger.error(
                f"Failed to perform job cleanup on project DB '{db_path}': {err}"
            )

    return total_cleaned