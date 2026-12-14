from collections.abc import Generator

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

_PLACEHOLDER_SESSION_SECRETS = {
    "dev-session-secret-change-me",
    "replace-with-a-random-local-secret",
    "change-me",
    "changeme",
    "secret",
}


class Settings(BaseSettings):
    database_url: str
    session_secret: str
    upload_dir: str = "uploads"
    app_name: str = "Customer Support Desk"

    model_config = SettingsConfigDict(env_file=".env", env_prefix="SUPPORT_DESK_")

    @field_validator("session_secret")
    @classmethod
    def validate_session_secret(cls, value: str) -> str:
        if value.strip().lower() in _PLACEHOLDER_SESSION_SECRETS:
            raise ValueError("SUPPORT_DESK_SESSION_SECRET must not be a known placeholder value")
        if len(value) < 32 or len(set(value)) < 8:
            raise ValueError("SUPPORT_DESK_SESSION_SECRET must be at least 32 characters with sufficient entropy")
        return value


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
