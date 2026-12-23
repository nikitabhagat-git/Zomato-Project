"""FastAPI entrypoint for Vercel and local uvicorn.

The browser form calls these routes. Ranking stays in src.recommend.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from src.config import PARQUET_PATH, PROJECT_ROOT, VOCABULARY_PATH
from src.filter import load_restaurants
from src.models import Preference, RecommendationResult
from src.recommend import recommend

PUBLIC_DIR = PROJECT_ROOT / "public"

app = FastAPI(title="Bangalore Picks")

_FRAME: pd.DataFrame | None = None


def get_frame() -> pd.DataFrame:
    """Load the cleaned table once per instance."""
    global _FRAME
    if _FRAME is None:
        if not PARQUET_PATH.exists():
            raise HTTPException(
                status_code=503,
                detail=(
                    "Restaurant table is missing. "
                    "Run python -m src.preprocess and redeploy."
                ),
            )
        _FRAME = load_restaurants()
    return _FRAME


def load_vocabularies() -> dict[str, list[str]]:
    if not VOCABULARY_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail="Locality and cuisine lists are missing. Run python -m src.preprocess.",
        )
    try:
        payload = json.loads(VOCABULARY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Locality and cuisine lists could not be read.",
        ) from exc

    locations = [str(item) for item in payload.get("locations", []) if str(item).strip()]
    cuisines = [str(item) for item in payload.get("cuisines", []) if str(item).strip()]
    if not locations or not cuisines:
        raise HTTPException(
            status_code=503,
            detail="Locality and cuisine lists are empty. Rebuild the table with python -m src.preprocess.",
        )
    return {"locations": locations, "cuisines": cuisines}


def _public_file(name: str) -> Path:
    path = PUBLIC_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Page asset is missing.")
    return path


@app.get("/")
def home() -> FileResponse:
    return FileResponse(_public_file("index.html"))


@app.get("/styles.css")
def styles() -> FileResponse:
    return FileResponse(_public_file("styles.css"), media_type="text/css")


@app.get("/app.js")
def script() -> FileResponse:
    return FileResponse(_public_file("app.js"), media_type="text/javascript")


@app.get("/api/health")
def health() -> dict[str, bool]:
    get_frame()
    load_vocabularies()
    return {"ok": True}


@app.get("/api/vocabularies")
def vocabularies() -> dict[str, list[str]]:
    return load_vocabularies()


@app.post("/api/recommend")
def recommend_restaurants(preference: Preference) -> RecommendationResult:
    return recommend(preference, frame=get_frame())
