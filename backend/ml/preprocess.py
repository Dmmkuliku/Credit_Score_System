"""Data cleaning utilities for raw supply-chain transaction files."""

from __future__ import annotations

import pandas as pd


def clean_transactions(transactions: pd.DataFrame) -> pd.DataFrame:
    df = transactions.copy()
    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce")

    numeric_cols = [
        "invoice_amount_tzs",
        "turnover_volume_tzs",
        "fulfillment_days",
        "payment_delay_days",
        "account_age_months",
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Impute missing fulfillment times with median (proposal: mean/median trends).
    if "fulfillment_days" in df.columns:
        median_fulfillment = df["fulfillment_days"].median()
        df["fulfillment_days"] = df["fulfillment_days"].fillna(median_fulfillment)

    # Clip extreme outliers at 1st/99th percentiles for key numeric fields.
    for col in ["invoice_amount_tzs", "turnover_volume_tzs", "payment_delay_days"]:
        if col not in df.columns:
            continue
        low, high = df[col].quantile([0.01, 0.99])
        df[col] = df[col].clip(lower=low, upper=high)

    df["is_default"] = df["is_default"].fillna(0).astype(int)
    df = df.dropna(subset=["sme_id", "order_date"])
    return df.reset_index(drop=True)


def clean_smes(smes: pd.DataFrame) -> pd.DataFrame:
    df = smes.copy()
    df["account_age_months"] = pd.to_numeric(df["account_age_months"], errors="coerce").fillna(12)
    if "credit_default" in df.columns:
        df["credit_default"] = df["credit_default"].fillna(0).astype(int)
    return df
