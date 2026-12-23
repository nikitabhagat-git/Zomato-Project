"""Project settings for the restaurant recommendation app.

Budget edges, shortlist sizes, and file paths live here. LLM credentials
are read from the environment (a local `.env` file when one is present).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
PARQUET_PATH = DATA_DIR / "restaurants.parquet"
VOCABULARY_PATH = DATA_DIR / "vocabularies.json"
RAW_CACHE_DIR = DATA_DIR / "raw"

DATASET_ID = "ManikaSaini/zomato-restaurant-recommendation"
# Cuisines that appear fewer times than this stay in the table but leave the dropdown.
CUISINE_MIN_FREQUENCY = 10

# Cost for two, in INR. Edges follow the cleaned cost distribution
# (about one third of restaurants in each band). Bands do not overlap.
BUDGET_LOW_MAX = 300
BUDGET_MEDIUM_MIN = 301
BUDGET_MEDIUM_MAX = 600
BUDGET_HIGH_MIN = 601

SHORTLIST_SIZE = 12
DISPLAY_SIZE = 5
DEFAULT_MIN_RATING = 3.5
EXTRA_PREFERENCE_CAP = 500
LLM_TIMEOUT_SECONDS = 30.0
LLM_TEMPERATURE = 0.2
DEFAULT_LLM_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_LLM_MODEL = "openai/gpt-oss-20b"

load_dotenv(PROJECT_ROOT / ".env")


def _env_or_default(name: str, default: str) -> str:
    value = os.getenv(name, default)
    if value is None:
        return default
    stripped = value.strip()
    return stripped or default


LLM_BASE_URL = _env_or_default("LLM_BASE_URL", DEFAULT_LLM_BASE_URL)
LLM_API_KEY = (os.getenv("LLM_API_KEY") or "").strip()
LLM_MODEL = _env_or_default("LLM_MODEL", DEFAULT_LLM_MODEL)
