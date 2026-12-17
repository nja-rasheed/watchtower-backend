import os
import ssl
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")

ssl_context = ssl.create_default_context(cafile="prod-ca-2021.crt")

engine = create_engine(
    DATABASE_URL,
    connect_args={"ssl_context": ssl_context},
    pool_size=5,          # Keep at most 5 idle connections open
    max_overflow=2,       # Allow at most 2 temporary extra connections (max 7 total)
    pool_pre_ping=True,   # Verify connections are alive before using them
    pool_recycle=300,
    pool_timeout=30,
)
sessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = sessionLocal()
    try:
        yield db
    finally:
        db.close()