from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.declarative import declarative_base

SQLALCHEMY_DB_URL = "postgresql://postgres:395010@localhost:5432/postgres"

engine = create_engine(SQLALCHEMY_DB_URL)

SessionLocal = sessionmaker(
    bind = engine,
    autocommit=False,
    autoflush=False

)

Base = declarative_base()
