"""Apply transactional PostgreSQL schema revisions before serving traffic."""
from pathlib import Path
from sqlalchemy import text
from app.config import settings  # Load project environment before engine construction.
from app.db.session import engine


def migrate():
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(75410329)"))
        conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS schema_revisions (version INTEGER PRIMARY KEY)")
        if conn.scalar(text("SELECT count(*) FROM schema_revisions WHERE version = 1")):
            return
        script = Path(__file__).with_name("001_initial.sql").read_text(encoding="utf-8")
        for statement in script.split(";"):
            if statement.strip():
                conn.exec_driver_sql(statement)
        conn.execute(text("INSERT INTO schema_revisions(version) VALUES (1)"))


if __name__ == "__main__":
    migrate()
