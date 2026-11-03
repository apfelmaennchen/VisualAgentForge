# visual_agent_forge/backend/core/database.py
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Generator, Tuple, Union

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
import sqlite_vec

from visual_agent_forge.schemas.jobs import JOB_CANCELLED, JOB_STARTED
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.models import Base, AgentJob
from visual_agent_forge.config import settings

# Global cache for database engines and session factories: { db_path: (engine, session_factory) }
_engine_cache: Dict[str, Tuple[Engine, sessionmaker]] = {}
# Guards the first opening of a database (reentrant: the orphan cleanup opens sessions)
_engine_lock = threading.RLock()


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
    else:
        _warn_no_extensions()


def sqlite_module() -> Any:
    """The DB-API module for the project databases: Python's sqlite3, or
    sqlean (sqlite3 with extension loading) where that cannot load the
    vector search (sqlite-vec). Some macOS builds of Python (python.org,
    Apple) are compiled without it."""
    if hasattr(sqlite3.Connection, "enable_load_extension"):
        return None  # SQLAlchemy's default: sqlite3
    try:
        import sqlean  # installed on macOS (pyproject.toml)
    except ImportError:
        return None
    return sqlean.dbapi2


_warned = False


def _warn_no_extensions() -> None:
    global _warned
    if not _warned:
        _warned = True
        logger.error(
            "This Python's SQLite cannot load extensions: the knowledge search does not work. "
            "Install VAF with uv's own Python: uv tool install --reinstall --python-preference only-managed ..."
        )


def init_virtual_tables(db_session: Session) -> None:
    """Initializes the full-text table if it does not exist. The vector
    table follows when the first file is indexed: its size is the size of
    the embeddings model's vectors (knowledge/vector_index.py)."""
    conn = db_session.connection()

    # Full text as substrings (trigrams): a word of the question also finds
    # the compounds that end in it ("Proben" -> "Bodenproben"), which word
    # tokens never do. Filled from the chunks when it is new, so an index
    # from before needs no rebuild; the word table it replaces goes.
    exists = conn.execute(text("SELECT 1 FROM sqlite_master WHERE name = 'chunks_tri'")).first()
    if not exists:
        conn.execute(text("CREATE VIRTUAL TABLE chunks_tri USING fts5(content, file_path UNINDEXED, tokenize='trigram')"))
        conn.execute(text("INSERT INTO chunks_tri (rowid, content, file_path) SELECT id, content, file_path FROM chunks"))
    conn.execute(text("DROP TABLE IF EXISTS chunks_fts"))


def create_vector_table(conn: Any, dim: int) -> None:
    """The sqlite-vec table of the chunk vectors, for vectors of `dim` values."""
    conn.execute(
        text(f"""
            CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks USING vec0(
                chunk_id INTEGER PRIMARY KEY,
                embedding int8[{int(dim)}] distance_metric=cosine,
                file_path TEXT
            )
        """)
    )


def _get_or_create_engine_and_factory(
    db_path: Union[str, Path],
) -> Tuple[Engine, sessionmaker]:
    """Retrieves or creates a cached Engine and sessionmaker for a project DB path."""
    db_str = str(db_path)
    cached = _engine_cache.get(db_str)
    if cached is not None:
        return cached
    # Two threads opening a new database at once would both create its
    # tables ("table ... already exists"): the first one does, under the lock
    with _engine_lock:
        if db_str not in _engine_cache:
            _create_engine_and_factory(db_str)
    return _engine_cache[db_str]


def _create_engine_and_factory(db_str: str) -> None:
    logger.info(f"Initializing database engine and schema for: {db_str}")
    Path(db_str).parent.mkdir(parents=True, exist_ok=True)

    module = sqlite_module()
    engine = create_engine(
        f"sqlite:///{db_str}",
        connect_args={"check_same_thread": False, "timeout": 30},
        **({"module": module} if module else {}),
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
    if _clean_up_on_open:
        _clean_up_orphans(db_str, factory)


# Columns added to existing tables after their first release. create_all()
# creates missing tables but never alters existing ones, so databases of
# older projects get these columns here: (table, column, SQL definition).
ADDED_COLUMNS: list[Tuple[str, str, str]] = [
    ("session_messages", "status", "VARCHAR NOT NULL DEFAULT 'completed'"),
    ("agent_jobs", "pid", "INTEGER"),
    ("flow_runs", "pid", "INTEGER"),
    ("knowledge_files", "language", "VARCHAR"),
    ("knowledge_files", "chunking", "VARCHAR"),
    ("trigger_fires", "subject", "VARCHAR"),
    ("trigger_states", "cursor", "VARCHAR"),
    ("trigger_states", "token", "VARCHAR"),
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


def close_all_engines() -> None:
    """Disposes all cached SQLAlchemy engines and clears the cache."""
    for engine, _ in _engine_cache.values():
        engine.dispose()
    _engine_cache.clear()

# Set by the server at startup: the first time it opens a project's
# database, it cleans up what a stopped server or CLI left "running". Not
# in the CLI: it must not touch the runs of a server working at the same time.
_clean_up_on_open = False


def enable_orphan_cleanup() -> None:
    global _clean_up_on_open
    _clean_up_on_open = True


def _clean_up_orphans(db_str: str, factory: sessionmaker) -> None:
    """Jobs, their turns and flow runs still marked running whose process is
    gone (see core/processes.py) are closed; the steps saved so far stay."""
    from visual_agent_forge.backend.core.processes import owned_elsewhere
    from visual_agent_forge.backend.models.flows import FlowRun
    from visual_agent_forge.backend.services.db_services import interrupt_running_messages
    from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus

    try:
        with factory() as db:
            started = db.query(AgentJob).filter(AgentJob.status == JOB_STARTED).all()
            elsewhere = {job.id for job in started if owned_elsewhere(job.pid)}
            orphans = [job for job in started if job.id not in elsewhere]
            for job in orphans:
                job.status = JOB_CANCELLED
                job.error_message = "Stopped: Visual Agent Forge ended while this job ran."
            db.commit()
            turns = interrupt_running_messages(db, keep_job_ids=elsewhere)

            runs = 0
            for row in db.query(FlowRun).filter(FlowRun.status == FlowRunStatus.RUNNING.value).all():
                if owned_elsewhere(row.pid):
                    continue
                state = FlowRunState.model_validate_json(row.state_json)
                state.status = FlowRunStatus.FAILED
                state.error = "Interrupted: the server stopped while this run was active."
                row.status, row.error = state.status.value, state.error
                row.state_json = state.model_dump_json()
                runs += 1
            db.commit()
        if orphans or turns or runs:
            logger.warning(
                f"Cleaned up after a stop: {len(orphans)} job(s), {turns} turn(s), {runs} flow run(s) "
                f"marked as ended in {db_str}"
                + (f"; {len(elsewhere)} job(s) still running in another process." if elsewhere else ".")
            )
    except Exception as err:
        logger.error(f"Could not clean up after a stop in {db_str}: {err}")
