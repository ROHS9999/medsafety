import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# DATABASE_URL = "sqlite:///./medsafety.db"

# engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


load_dotenv()


def database_url(raw=None) -> str:
    
    url = (os.getenv("DATABASE_URL", "") if raw is None else raw).strip()
    if not url:
        return "sqlite:///./medsafety.db"
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


DATABASE_URL = database_url()

if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    # pool_pre_ping: a free database that went to sleep closes old connections; test one before using it.
    engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_recycle=300)


SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()