"""FastAPI entrypoint for the SME credit risk platform."""

from __future__ import annotations

from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Allow importing the top-level `ml` package and `app` package.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.routes import router
from app.db.database import init_db

app = FastAPI(
    title="SME Value Chain Credit Risk API",
    description=(
        "Machine learning-based credit risk assessment for Tanzanian SME "
        "value chain financing, with SME/lender authentication, CSV statements, "
        "transaction upload, and loan eligibility prediction."
    ),
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api")


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.get("/")
def root():
    return {
        "name": "SME Value Chain Credit Risk API",
        "docs": "/docs",
        "health": "/api/health",
    }
