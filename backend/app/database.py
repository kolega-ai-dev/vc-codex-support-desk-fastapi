from collections.abc import Generator

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://supportdesk:supportdesk@localhost:5433/supportdesk"
    session_secret: str = "dev-session-secret-change-me"
    upload_dir: str = "uploads"
    app_name: str = "Customer Support Desk"

    model_config = SettingsConfigDict(env_file=".env", env_prefix="SUPPORT_DESK_")


settings = Settings()
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
