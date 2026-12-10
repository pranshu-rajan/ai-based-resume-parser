import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# Default to SQLite for seamless zero-config local run, support PostgreSQL on Render
DATABASE_URL = os.getenv("DATABASE_URL") or "sqlite:///./talentintel.db"

# Render uses postgres:// which SQLAlchemy 1.4+ expects as postgresql://
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

if os.getenv("RENDER") == "true" and DATABASE_URL.startswith("sqlite:"):
    raise RuntimeError("Set DATABASE_URL to your Neon PostgreSQL connection string on Render.")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite:") else {}
engine_kwargs = {
    "connect_args": connect_args,
    "hide_parameters": True,
    "echo": False
}

# Production connection pooling for PostgreSQL (e.g. Render, Supabase, Neon)
if not DATABASE_URL.startswith("sqlite:"):
    engine_kwargs.update({
        "pool_pre_ping": True,  # Auto-reconnect dropped connections
        "pool_recycle": 300,    # Recycle connections after 5 mins to prevent stale sockets
        "pool_size": 3,
        "max_overflow": 2
    })

engine = create_engine(
    DATABASE_URL,
    **engine_kwargs
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    """Dependency for FastAPI route handlers."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    """Initialize database tables."""
    Base.metadata.create_all(bind=engine)
