"""Every setting in one place. Values come from the environment or a local .env file.

"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- which implementation sits behind each port ---
    embedder: str = "fastembed"     # hash | fastembed

    # --- data ---
    database_url: str = "postgresql://docintel_app:app@localhost:5433/docintel"
    admin_database_url: str = "postgresql://postgres:postgres@localhost:5433/docintel"
    embed_dim: int = 384
    data_dir: Path = ROOT / "data"


    # --- pipeline ---
    max_upload_mb: int = 20
    max_pages: int = 100
    max_attempts: int = 3

    # --- protection ---
    auth_secret: str = "change-me-in-production"
    access_code: str = ""           # when set, sign-in needs this code (use it on any public URL)


@lru_cache
def get_settings() -> Settings:
    return Settings()
