"""Load trained models and produce credit scores."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "artifacts"
PROCESSED = ROOT / "data" / "processed"


def risk_band(prob: float) -> str:
    if prob < 0.25:
        return "low"
    if prob < 0.50:
        return "moderate"
    if prob < 0.75:
        return "high"
    return "very_high"


def probability_to_score(prob: float) -> int:
    return int(round(1000 * (1 - float(prob))))


@lru_cache(maxsize=1)
def load_metrics() -> dict:
    path = ARTIFACTS / "metrics.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=2)
def load_model(model_name: str | None = None):
    metrics = load_metrics()
    name = model_name or metrics.get("best_model") or "random_forest"
    path = ARTIFACTS / f"{name}.joblib"
    if not path.exists():
        raise FileNotFoundError(
            f"Model artifact not found: {path}. Run scripts/bootstrap.py first."
        )
    return name, joblib.load(path)


def score_feature_frame(features: pd.DataFrame, model_name: str | None = None) -> pd.DataFrame:
    name, model = load_model(model_name)
    from ml.features import FEATURE_COLUMNS  # local import to keep app startup light

    missing = [c for c in FEATURE_COLUMNS if c not in features.columns]
    if missing:
        raise ValueError(f"Missing required features: {missing}")

    out = features.copy()
    proba = model.predict_proba(out[FEATURE_COLUMNS])[:, 1]
    out["default_probability"] = proba
    out["credit_score"] = [probability_to_score(p) for p in proba]
    out["risk_band"] = [risk_band(p) for p in proba]
    out["model_used"] = name
    return out


def score_single(payload: dict, model_name: str | None = None) -> dict:
    frame = pd.DataFrame([payload])
    scored = score_feature_frame(frame, model_name=model_name).iloc[0]
    return {
        "sme_id": payload.get("sme_id"),
        "credit_score": int(scored["credit_score"]),
        "default_probability": float(scored["default_probability"]),
        "risk_band": scored["risk_band"],
        "model_used": scored["model_used"],
    }
