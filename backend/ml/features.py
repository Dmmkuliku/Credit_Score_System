"""Feature engineering: convert raw transactions into SME-level predictors."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder


# Note: SME credit_default labels are generated independently of these features.
# Transaction default incidence is retained as a noisy behavioural signal only.
FEATURE_COLUMNS = [
    "account_age_months",
    "n_transactions",
    "transaction_frequency_per_month",
    "avg_invoice_amount",
    "total_turnover",
    "avg_turnover",
    "avg_fulfillment_days",
    "avg_payment_delay",
    "payment_consistency",
    "late_payment_rate",
    "txn_default_rate",
    "unique_counterparties",
    "compliance_score",
    "sector",
    "enterprise_size",
]

NUMERIC_FEATURES = [
    "account_age_months",
    "n_transactions",
    "transaction_frequency_per_month",
    "avg_invoice_amount",
    "total_turnover",
    "avg_turnover",
    "avg_fulfillment_days",
    "avg_payment_delay",
    "payment_consistency",
    "late_payment_rate",
    "txn_default_rate",
    "unique_counterparties",
    "compliance_score",
]

CATEGORICAL_FEATURES = ["sector", "enterprise_size"]


def engineer_sme_features(
    smes: pd.DataFrame,
    transactions: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate transaction behavior into predictive SME features."""
    txn = transactions.copy()
    txn["order_date"] = pd.to_datetime(txn["order_date"])

    grouped = txn.groupby("sme_id")
    agg = grouped.agg(
        n_transactions=("transaction_id", "count"),
        avg_invoice_amount=("invoice_amount_tzs", "mean"),
        total_turnover=("turnover_volume_tzs", "sum"),
        avg_turnover=("turnover_volume_tzs", "mean"),
        avg_fulfillment_days=("fulfillment_days", "mean"),
        avg_payment_delay=("payment_delay_days", "mean"),
        payment_delay_std=("payment_delay_days", "std"),
        late_payment_rate=("payment_delay_days", lambda s: (s > 7).mean()),
        txn_default_rate=("is_default", "mean"),
        unique_counterparties=("counterparty_id", "nunique"),
        first_order=("order_date", "min"),
        last_order=("order_date", "max"),
    ).reset_index()

    span_days = (agg["last_order"] - agg["first_order"]).dt.days.clip(lower=30)
    agg["transaction_frequency_per_month"] = agg["n_transactions"] / (span_days / 30.0)
    agg["payment_consistency"] = 1 / (1 + agg["payment_delay_std"].fillna(0))
    # Compliance blends on-time fulfillment/payment with low default incidence.
    on_time_fulfillment = 1 - np.clip(agg["avg_fulfillment_days"] / 30.0, 0, 1)
    on_time_payment = 1 - np.clip(agg["avg_payment_delay"] / 45.0, 0, 1)
    agg["compliance_score"] = (
        0.35 * on_time_fulfillment
        + 0.35 * on_time_payment
        + 0.20 * (1 - agg["txn_default_rate"])
        + 0.10 * agg["payment_consistency"]
    )

    keep_sme_cols = [
        c
        for c in [
            "sme_id",
            "business_name",
            "sector",
            "region",
            "enterprise_size",
            "account_age_months",
            "credit_default",
        ]
        if c in smes.columns
    ]
    features = smes[keep_sme_cols].merge(agg, on="sme_id", how="inner")

    # Prefer engineered aggregates when both sides provide overlapping fields.
    for col in ["n_transactions", "total_turnover", "avg_payment_delay", "txn_default_rate"]:
        raw = f"{col}_x"
        eng = f"{col}_y"
        if raw in features.columns and eng in features.columns:
            features[col] = features[eng]
            features = features.drop(columns=[raw, eng])

    return features


def build_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            ("num", MinMaxScaler(), NUMERIC_FEATURES),
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ]
    )


def model_matrix(features: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series | None]:
    X = features[FEATURE_COLUMNS].copy()
    y = features["credit_default"] if "credit_default" in features.columns else None
    return X, y
