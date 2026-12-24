"""Every setting in one place. Values come from the environment or a local .env file.

The same code runs on a laptop and on AWS. Only these settings change.
"""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- which implementation sits behind each port ---
    storage: str = "local"          # local | s3
    queue: str = "postgres"         # postgres | sqs
    ocr: str = "tesseract"          # tesseract | textract | llamaparse      pages that are only a photo
    figures: str = "off"            # off | llamaparse | model               charts and photos inside a page
    embedder: str = "fastembed"     # hash | fastembed | bedrock | openai
    reranker: str = "cross-encoder"  # none | cross-encoder | llm

    # --- models: "offline" needs no key; otherwise "<provider>:<model id>" ---
    model: str = "offline"
    small_model: str = ""           # cheap model for routing and grading; empty = same as model
    fallback_model: str = ""        # used when the main model keeps failing

    # --- data ---
    database_url: str = "postgresql://docintel_app:app@localhost:5433/docintel"
    admin_database_url: str = "postgresql://postgres:postgres@localhost:5433/docintel"
    database_iam: bool = False      # sign in with an IAM token instead of a password (Aurora)
    embed_dim: int = 384
    data_dir: Path = ROOT / "data"

    # --- AWS ---
    aws_region: str = "us-east-1"
    s3_bucket: str = ""
    sqs_queue_url: str = ""
    bedrock_embed_model: str = "amazon.titan-embed-text-v2:0"

    # --- pipeline ---
    max_upload_mb: int = 20
    max_pages: int = 100
    max_attempts: int = 3
    review_below: float = 0.8       # a required field under this confidence goes to a person
    llamaparse_tier: str = "agentic"  # cost_effective: 3 credits a page | agentic: 10 | agentic_plus: 25

    # --- retrieval ---
    default_strategy: str = "advanced"
    top_k: int = 5
    candidates: int = 20

    # --- watching: empty = traces stay in our own table ---
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "http://localhost:3000"      # your own Langfuse. The free cloud: https://cloud.langfuse.com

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
    if path := os.environ.get("SECRETS_PATH"):
        from .adapters.aws import load_secrets
        load_secrets(path, os.environ.get("AWS_REGION", "us-east-1"))
    return Settings()
