"""Every setting in one place. Values come from the environment or a local .env file.

"""

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- which implementation sits behind each port ---
    embedder: str = "fastembed"     # hash | fastembed | openai
    reranker: str = "cross-encoder"  # none | cross-encoder

    # --- models: "offline" needs no key; otherwise "<provider>:<model id>" ---
    model: str = "offline"
    small_model: str = ""           # cheap model for routing and grading; empty = same as model
    fallback_model: str = ""        # used when the main model keeps failing

    # --- data ---
    database_url: str = "postgresql://docintel_app:app@localhost:5433/docintel"
    admin_database_url: str = "postgresql://postgres:postgres@localhost:5433/docintel"
    embed_dim: int = 384
    data_dir: Path = ROOT / "data"

    aws_region: str = "us-east-1"   # only for models on Amazon Bedrock

    # --- pipeline ---
    max_upload_mb: int = 20
    max_pages: int = 100
    max_attempts: int = 3
    review_below: float = 0.8       # a required field under this confidence goes to a person

    # --- retrieval ---
    default_strategy: str = "advanced"
    top_k: int = 5
    candidates: int = 20

    # --- agent limits ---
    agent_max_steps: int = 8

    # --- protection ---
    auth_secret: str = "change-me-in-production"
    access_code: str = ""           # when set, sign-in needs this code (use it on any public URL)
    requests_per_minute: int = 20
    daily_budget_usd: float = 1.00  # hard stop for model spend per day, across all users
    cache_similarity: float = 0.97
    cache_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    load_dotenv(ROOT / ".env")      # OpenAI, Anthropic and AWS libraries look for their keys in the environment
    return Settings()
