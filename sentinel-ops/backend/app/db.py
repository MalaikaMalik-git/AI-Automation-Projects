import logging

from sqlalchemy import create_engine,text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker,Session
from collections.abc import Generator
from app.config import settings

logger = logging.getLogger(__name__)

engine:Engine= create_engine(settings.database_url,pool_pre_ping=True)
SessionLocal=sessionmaker(bind=engine,autoflush=False,autocommit=False)

def get_db()->Generator[Session,None,None]:
    """One database session per request. It closes even when the request fails."""
    db=SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_postgres()->tuple[str,str|None]:
    """Return ("ok", None) or ("down", error message). Never raises."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return "ok",None
    except Exception as e:
        logger.warning("postgres health check failed: %s", e)
        return "down",str(e)

