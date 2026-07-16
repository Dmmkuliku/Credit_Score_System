"""Load processed CSVs into SQLite and seed demo SME / lender accounts."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from app.auth.security import hash_password, utcnow
from app.db.database import SME, SessionToken, Transaction, User, init_db, SessionLocal
from app.services.loan_eligibility import MIN_TRANSACTIONS_FOR_SCORE, predict_loan_amount

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"
RAW = ROOT / "data" / "raw"

DEMO_PASSWORD = "demo1234"


def _seed_demo_users(db: Session) -> dict:
    db.query(SessionToken).delete()

    # Prefer an SME that already has enough transactions for scoring.
    candidate = (
        db.query(SME)
        .filter(SME.n_transactions >= MIN_TRANSACTIONS_FOR_SCORE)
        .order_by(SME.credit_score.desc())
        .first()
    )
    if not candidate:
        candidate = db.query(SME).order_by(SME.n_transactions.desc()).first()

    created = {"sme": None, "lender": None}
    if candidate:
        existing_sme_user = db.query(User).filter(User.email == "sme@demo.tz").first()
        if existing_sme_user:
            existing_sme_user.password_hash = hash_password(DEMO_PASSWORD)
            existing_sme_user.sme_id = candidate.sme_id
            existing_sme_user.full_name = candidate.business_name
            existing_sme_user.role = "sme"
            created["sme"] = existing_sme_user.email
        else:
            db.add(
                User(
                    email="sme@demo.tz",
                    password_hash=hash_password(DEMO_PASSWORD),
                    full_name=candidate.business_name or "Demo SME",
                    role="sme",
                    sme_id=candidate.sme_id,
                    institution_name=None,
                    created_at=utcnow(),
                )
            )
            created["sme"] = "sme@demo.tz"

    existing_lender = db.query(User).filter(User.email == "lender@demo.tz").first()
    if existing_lender:
        existing_lender.password_hash = hash_password(DEMO_PASSWORD)
        existing_lender.role = "lender"
        existing_lender.institution_name = "Vuli Capital Partners"
        created["lender"] = existing_lender.email
    else:
        db.add(
            User(
                email="lender@demo.tz",
                password_hash=hash_password(DEMO_PASSWORD),
                full_name="Demo Lender",
                role="lender",
                sme_id=None,
                institution_name="Vuli Capital Partners",
                created_at=utcnow(),
            )
        )
        created["lender"] = "lender@demo.tz"

    db.commit()
    return created


def seed_database() -> dict:
    init_db()
    scored_path = PROCESSED / "sme_scored.csv"
    txn_path = RAW / "transactions.csv"
    if not scored_path.exists() or not txn_path.exists():
        raise FileNotFoundError("Missing processed/raw data. Run bootstrap.py first.")

    smes = pd.read_csv(scored_path)
    transactions = pd.read_csv(txn_path)
    transactions["order_date"] = pd.to_datetime(transactions["order_date"])

    db: Session = SessionLocal()
    try:
        db.query(SessionToken).delete()
        db.query(User).delete()
        db.query(Transaction).delete()
        db.query(SME).delete()
        db.commit()

        sme_rows = []
        for row in smes.to_dict(orient="records"):
            n_txns = int(row.get("n_transactions") or 0)
            credit_score = int(row.get("credit_score") or 0) if n_txns >= MIN_TRANSACTIONS_FOR_SCORE else None
            default_probability = (
                float(row.get("default_probability") or 0)
                if n_txns >= MIN_TRANSACTIONS_FOR_SCORE
                else None
            )
            risk = row.get("risk_band") if n_txns >= MIN_TRANSACTIONS_FOR_SCORE else None
            predicted = predict_loan_amount(
                credit_score=credit_score,
                risk_band=risk,
                total_turnover=float(row.get("total_turnover") or 0),
                account_age_months=int(row.get("account_age_months") or 0),
                n_transactions=n_txns,
            )
            sme_rows.append(
                SME(
                    sme_id=row["sme_id"],
                    business_name=row.get("business_name") or row["sme_id"],
                    sector=row.get("sector"),
                    region=row.get("region"),
                    enterprise_size=row.get("enterprise_size"),
                    account_age_months=int(row.get("account_age_months") or 0),
                    credit_default=int(row.get("credit_default") or 0),
                    credit_score=credit_score,
                    default_probability=default_probability,
                    risk_band=risk,
                    n_transactions=n_txns,
                    total_turnover=float(row.get("total_turnover") or 0),
                    avg_payment_delay=float(row.get("avg_payment_delay") or 0),
                    payment_consistency=float(row.get("payment_consistency") or 0),
                    compliance_score=float(row.get("compliance_score") or 0),
                    late_payment_rate=float(row.get("late_payment_rate") or 0),
                    txn_default_rate=float(row.get("txn_default_rate") or 0),
                    unique_counterparties=int(row.get("unique_counterparties") or 0),
                    predicted_loan_amount=predicted,
                )
            )
        db.bulk_save_objects(sme_rows)

        txn_rows = []
        for row in transactions.to_dict(orient="records"):
            txn_rows.append(
                Transaction(
                    transaction_id=row["transaction_id"],
                    sme_id=row["sme_id"],
                    counterparty_id=row.get("counterparty_id"),
                    order_date=row.get("order_date"),
                    invoice_amount_tzs=float(row.get("invoice_amount_tzs") or 0),
                    turnover_volume_tzs=float(row.get("turnover_volume_tzs") or 0),
                    fulfillment_days=float(row["fulfillment_days"])
                    if pd.notna(row.get("fulfillment_days"))
                    else None,
                    payment_delay_days=int(row.get("payment_delay_days") or 0),
                    is_default=int(row.get("is_default") or 0),
                    channel=row.get("channel"),
                    account_age_months=int(row.get("account_age_months") or 0),
                )
            )
        db.bulk_save_objects(txn_rows)
        db.commit()

        demos = _seed_demo_users(db)
        return {
            "smes": len(sme_rows),
            "transactions": len(txn_rows),
            "demo_users": demos,
            "demo_password": DEMO_PASSWORD,
        }
    finally:
        db.close()
