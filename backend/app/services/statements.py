"""CSV e-statement export and transaction import helpers."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Iterable

import pandas as pd
from sqlalchemy.orm import Session

from app.db.database import Transaction
from app.services.rescore import rescore_sme

STATEMENT_COLUMNS = [
    "transaction_id",
    "sme_id",
    "order_date",
    "counterparty_id",
    "invoice_amount_tzs",
    "turnover_volume_tzs",
    "fulfillment_days",
    "payment_delay_days",
    "is_default",
    "channel",
]

UPLOAD_ALIASES = {
    "transaction_id": ["transaction_id", "txn_id", "id"],
    "order_date": ["order_date", "date", "txn_date", "transaction_date"],
    "counterparty_id": ["counterparty_id", "counterparty", "partner", "buyer"],
    "invoice_amount_tzs": ["invoice_amount_tzs", "invoice_amount", "amount", "amount_tzs"],
    "turnover_volume_tzs": ["turnover_volume_tzs", "turnover", "turnover_tzs"],
    "fulfillment_days": ["fulfillment_days", "fulfillment"],
    "payment_delay_days": ["payment_delay_days", "payment_delay", "delay_days"],
    "is_default": ["is_default", "default", "defaulted"],
    "channel": ["channel", "payment_channel", "source"],
}


def build_statement_csv(transactions: Iterable[Transaction]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=STATEMENT_COLUMNS)
    writer.writeheader()
    for txn in transactions:
        writer.writerow(
            {
                "transaction_id": txn.transaction_id,
                "sme_id": txn.sme_id,
                "order_date": txn.order_date.isoformat() if txn.order_date else "",
                "counterparty_id": txn.counterparty_id or "",
                "invoice_amount_tzs": txn.invoice_amount_tzs or 0,
                "turnover_volume_tzs": txn.turnover_volume_tzs or 0,
                "fulfillment_days": txn.fulfillment_days
                if txn.fulfillment_days is not None
                else "",
                "payment_delay_days": txn.payment_delay_days or 0,
                "is_default": txn.is_default or 0,
                "channel": txn.channel or "",
            }
        )
    return buffer.getvalue()


def _map_columns(columns: list[str]) -> dict[str, str]:
    lowered = {c.lower().strip(): c for c in columns}
    mapping: dict[str, str] = {}
    for canonical, aliases in UPLOAD_ALIASES.items():
        for alias in aliases:
            if alias in lowered:
                mapping[canonical] = lowered[alias]
                break
    return mapping


def import_transactions_csv(db: Session, sme_id: str, content: bytes) -> dict:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8 encoded") from exc

    frame = pd.read_csv(io.StringIO(text))
    if frame.empty:
        raise ValueError("CSV contains no rows")

    mapping = _map_columns(list(frame.columns.astype(str)))
    required = ["order_date", "invoice_amount_tzs"]
    missing = [c for c in required if c not in mapping]
    if missing:
        raise ValueError(
            "CSV missing required columns: "
            + ", ".join(missing)
            + ". Accepted aliases include date/amount."
        )

    created = 0
    skipped = 0
    for _, row in frame.iterrows():
        txn_id_col = mapping.get("transaction_id")
        txn_id = str(row[txn_id_col]).strip() if txn_id_col else ""
        if not txn_id or txn_id.lower() == "nan":
            txn_id = f"UPL-{uuid.uuid4().hex[:12].upper()}"

        existing = db.query(Transaction).filter(Transaction.transaction_id == txn_id).first()
        if existing:
            skipped += 1
            continue

        order_raw = row[mapping["order_date"]]
        try:
            order_date = pd.to_datetime(order_raw).to_pydatetime()
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"Invalid order_date value: {order_raw}") from exc

        amount = float(row[mapping["invoice_amount_tzs"]] or 0)
        turnover_col = mapping.get("turnover_volume_tzs")
        turnover = float(row[turnover_col]) if turnover_col else amount

        delay_col = mapping.get("payment_delay_days")
        fulfill_col = mapping.get("fulfillment_days")
        default_col = mapping.get("is_default")
        counter_col = mapping.get("counterparty_id")
        channel_col = mapping.get("channel")

        db.add(
            Transaction(
                transaction_id=txn_id,
                sme_id=sme_id,
                counterparty_id=str(row[counter_col]) if counter_col else "UPLOADED",
                order_date=order_date if isinstance(order_date, datetime) else datetime.utcnow(),
                invoice_amount_tzs=amount,
                turnover_volume_tzs=turnover,
                fulfillment_days=float(row[fulfill_col])
                if fulfill_col and pd.notna(row[fulfill_col])
                else 7.0,
                payment_delay_days=int(float(row[delay_col]))
                if delay_col and pd.notna(row[delay_col])
                else 0,
                is_default=int(float(row[default_col]))
                if default_col and pd.notna(row[default_col])
                else 0,
                channel=str(row[channel_col]) if channel_col else "csv_upload",
                account_age_months=None,
            )
        )
        created += 1

    db.commit()
    sme = rescore_sme(db, sme_id)
    return {
        "created": created,
        "skipped_duplicates": skipped,
        "n_transactions": sme.n_transactions if sme else 0,
        "credit_score": sme.credit_score if sme else None,
        "predicted_loan_amount_tzs": sme.predicted_loan_amount if sme else None,
        "score_ready": bool(sme and (sme.n_transactions or 0) >= 5),
    }
