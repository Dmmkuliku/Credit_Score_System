"""Predict working-capital loan eligibility from credit score behaviour."""

from __future__ import annotations

from typing import Any

MIN_TRANSACTIONS_FOR_SCORE = 5

RISK_MULTIPLIER = {
    "low": 1.0,
    "moderate": 0.7,
    "high": 0.4,
    "very_high": 0.15,
}


def predict_loan_amount(
    *,
    credit_score: int | None,
    risk_band: str | None,
    total_turnover: float | None,
    account_age_months: int | None,
    n_transactions: int | None,
) -> float | None:
    """Estimate how much working capital an SME may qualify for (TZS)."""
    txns = int(n_transactions or 0)
    if txns < MIN_TRANSACTIONS_FOR_SCORE or not credit_score:
        return None

    months = max(int(account_age_months or 1), 1)
    monthly_turnover = float(total_turnover or 0) / months
    score_factor = max(0.05, min(1.0, float(credit_score) / 1000.0))
    band_mult = RISK_MULTIPLIER.get((risk_band or "moderate").lower(), 0.3)

    # Up to ~3 months of turnover, tempered by score and risk band.
    raw = monthly_turnover * 3.0 * score_factor * band_mult
    if raw <= 0:
        return 0.0
    # Round to nearest 10,000 TZS for readable offers.
    return float(int(round(raw / 10_000.0) * 10_000))


def eligibility_payload(sme: Any) -> dict:
    n_txns = int(getattr(sme, "n_transactions", 0) or 0)
    score_ready = n_txns >= MIN_TRANSACTIONS_FOR_SCORE
    predicted = None
    if score_ready:
        predicted = getattr(sme, "predicted_loan_amount", None)
        if predicted is None:
            predicted = predict_loan_amount(
                credit_score=getattr(sme, "credit_score", None),
                risk_band=getattr(sme, "risk_band", None),
                total_turnover=getattr(sme, "total_turnover", None),
                account_age_months=getattr(sme, "account_age_months", None),
                n_transactions=n_txns,
            )

    return {
        "score_ready": score_ready,
        "min_transactions_required": MIN_TRANSACTIONS_FOR_SCORE,
        "transactions_recorded": n_txns,
        "transactions_needed": max(0, MIN_TRANSACTIONS_FOR_SCORE - n_txns),
        "credit_score": int(sme.credit_score) if score_ready and sme.credit_score is not None else None,
        "default_probability": float(sme.default_probability)
        if score_ready and sme.default_probability is not None
        else None,
        "risk_band": sme.risk_band if score_ready else None,
        "predicted_loan_amount_tzs": float(predicted) if predicted is not None else None,
        "message": (
            None
            if score_ready
            else (
                f"Credit score unlocks after at least {MIN_TRANSACTIONS_FOR_SCORE} "
                f"transactions. Record {max(0, MIN_TRANSACTIONS_FOR_SCORE - n_txns)} more."
            )
        ),
    }
