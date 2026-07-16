"""Load processed CSVs into SQLite for the API layer."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from app.db.database import SME, Transaction, init_db, SessionLocal

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"
RAW = ROOT / "data" / "raw"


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
        db.query(Transaction).delete()
        db.query(SME).delete()
        db.commit()

        sme_rows = []
        for row in smes.to_dict(orient="records"):
            sme_rows.append(
                SME(
                    sme_id=row["sme_id"],
                    business_name=row.get("business_name") or row["sme_id"],
                    sector=row.get("sector"),
                    region=row.get("region"),
                    enterprise_size=row.get("enterprise_size"),
                    account_age_months=int(row.get("account_age_months") or 0),
                    credit_default=int(row.get("credit_default") or 0),
                    credit_score=int(row.get("credit_score") or 0),
                    default_probability=float(row.get("default_probability") or 0),
                    risk_band=row.get("risk_band"),
                    n_transactions=int(row.get("n_transactions") or 0),
                    total_turnover=float(row.get("total_turnover") or 0),
                    avg_payment_delay=float(row.get("avg_payment_delay") or 0),
                    payment_consistency=float(row.get("payment_consistency") or 0),
                    compliance_score=float(row.get("compliance_score") or 0),
                    late_payment_rate=float(row.get("late_payment_rate") or 0),
                    txn_default_rate=float(row.get("txn_default_rate") or 0),
                    unique_counterparties=int(row.get("unique_counterparties") or 0),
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
        return {"smes": len(sme_rows), "transactions": len(txn_rows)}
    finally:
        db.close()
