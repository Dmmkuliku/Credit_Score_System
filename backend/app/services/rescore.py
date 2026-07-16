"""Recompute SME behavioural features and credit score from live transactions."""

from __future__ import annotations

from sqlalchemy.orm import Session

import pandas as pd

from app.db.database import SME, Transaction
from app.services.loan_eligibility import MIN_TRANSACTIONS_FOR_SCORE, predict_loan_amount
from app.services.scoring import risk_band, score_feature_frame


def rescore_sme(db: Session, sme_id: str) -> SME | None:
    sme = db.query(SME).filter(SME.sme_id == sme_id).first()
    if not sme:
        return None

    txns = db.query(Transaction).filter(Transaction.sme_id == sme_id).all()
    sme.n_transactions = len(txns)

    if not txns:
        sme.total_turnover = 0
        sme.avg_payment_delay = 0
        sme.payment_consistency = 0
        sme.compliance_score = 0
        sme.late_payment_rate = 0
        sme.txn_default_rate = 0
        sme.unique_counterparties = 0
        sme.credit_score = None
        sme.default_probability = None
        sme.risk_band = None
        sme.predicted_loan_amount = None
        db.commit()
        db.refresh(sme)
        return sme

    records = [
        {
            "transaction_id": t.transaction_id,
            "sme_id": t.sme_id,
            "counterparty_id": t.counterparty_id or "UNK",
            "order_date": t.order_date,
            "invoice_amount_tzs": t.invoice_amount_tzs or 0,
            "turnover_volume_tzs": t.turnover_volume_tzs or t.invoice_amount_tzs or 0,
            "fulfillment_days": t.fulfillment_days if t.fulfillment_days is not None else 7,
            "payment_delay_days": t.payment_delay_days or 0,
            "is_default": t.is_default or 0,
        }
        for t in txns
    ]
    txn_df = pd.DataFrame(records)
    txn_df["order_date"] = pd.to_datetime(txn_df["order_date"])

    n = len(txn_df)
    delays = txn_df["payment_delay_days"]
    sme.total_turnover = float(txn_df["turnover_volume_tzs"].sum())
    sme.avg_payment_delay = float(delays.mean())
    delay_std = float(delays.std(ddof=0) if n > 1 else 0)
    sme.payment_consistency = float(1 / (1 + delay_std))
    sme.late_payment_rate = float((delays > 7).mean())
    sme.txn_default_rate = float(txn_df["is_default"].mean())
    sme.unique_counterparties = int(txn_df["counterparty_id"].nunique())

    avg_fulfillment = float(txn_df["fulfillment_days"].mean())
    on_time_fulfillment = 1 - min(max(avg_fulfillment / 30.0, 0), 1)
    on_time_payment = 1 - min(max(sme.avg_payment_delay / 45.0, 0), 1)
    sme.compliance_score = float(
        0.35 * on_time_fulfillment
        + 0.35 * on_time_payment
        + 0.20 * (1 - sme.txn_default_rate)
        + 0.10 * sme.payment_consistency
    )

    if n < MIN_TRANSACTIONS_FOR_SCORE:
        sme.credit_score = None
        sme.default_probability = None
        sme.risk_band = None
        sme.predicted_loan_amount = None
        db.commit()
        db.refresh(sme)
        return sme

    span_days = max((txn_df["order_date"].max() - txn_df["order_date"].min()).days, 30)
    features = {
        "sme_id": sme.sme_id,
        "account_age_months": int(sme.account_age_months or 1),
        "n_transactions": n,
        "transaction_frequency_per_month": n / (span_days / 30.0),
        "avg_invoice_amount": float(txn_df["invoice_amount_tzs"].mean()),
        "total_turnover": sme.total_turnover,
        "avg_turnover": float(txn_df["turnover_volume_tzs"].mean()),
        "avg_fulfillment_days": avg_fulfillment,
        "avg_payment_delay": sme.avg_payment_delay,
        "payment_consistency": sme.payment_consistency,
        "late_payment_rate": sme.late_payment_rate,
        "txn_default_rate": sme.txn_default_rate,
        "unique_counterparties": sme.unique_counterparties,
        "compliance_score": sme.compliance_score,
        "sector": sme.sector or "Trade",
        "enterprise_size": sme.enterprise_size or "Micro",
    }

    try:
        scored = score_feature_frame(pd.DataFrame([features])).iloc[0]
        sme.credit_score = int(scored["credit_score"])
        sme.default_probability = float(scored["default_probability"])
        sme.risk_band = scored["risk_band"]
    except FileNotFoundError:
        # Fallback heuristic if models are not trained yet.
        heuristic_prob = min(
            0.95,
            max(
                0.02,
                0.45 * sme.late_payment_rate
                + 0.35 * sme.txn_default_rate
                + 0.20 * (1 - sme.payment_consistency),
            ),
        )
        sme.default_probability = heuristic_prob
        sme.credit_score = int(round(1000 * (1 - heuristic_prob)))
        sme.risk_band = risk_band(heuristic_prob)

    sme.predicted_loan_amount = predict_loan_amount(
        credit_score=sme.credit_score,
        risk_band=sme.risk_band,
        total_turnover=sme.total_turnover,
        account_age_months=sme.account_age_months,
        n_transactions=sme.n_transactions,
    )
    db.commit()
    db.refresh(sme)
    return sme
