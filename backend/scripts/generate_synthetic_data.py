"""
Generate a synthetic Tanzanian SME supply-chain transaction dataset.

Fields align with the project proposal:
- order records, invoice fulfillment times, payment default indicators,
  account age, turnover volumes, and transaction frequencies.

Labels are assigned from a latent risk process (not a deterministic rule on
model features) to avoid target leakage during training.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

SECTORS = [
    "agriculture",
    "manufacturing",
    "wholesale_trade",
    "retail_trade",
    "logistics",
    "food_processing",
]

REGIONS = [
    "Dar es Salaam",
    "Arusha",
    "Mwanza",
    "Dodoma",
    "Mbeya",
    "Morogoro",
    "Kilimanjaro",
    "Tanga",
]


def _sme_profiles(n_smes: int, rng: np.random.Generator) -> pd.DataFrame:
    account_ages = rng.integers(3, 96, size=n_smes)
    size_factor = rng.choice(
        ["micro", "small", "medium"],
        size=n_smes,
        p=[0.45, 0.40, 0.15],
    )
    size_risk = np.array(
        [{"micro": 0.14, "small": 0.05, "medium": -0.08}[s] for s in size_factor]
    )
    age_risk = np.clip((18 - account_ages) / 140, -0.12, 0.18)
    sector = rng.choice(SECTORS, size=n_smes)
    sector_risk = np.array(
        [
            {
                "agriculture": 0.06,
                "manufacturing": 0.02,
                "wholesale_trade": 0.0,
                "retail_trade": 0.03,
                "logistics": 0.01,
                "food_processing": 0.04,
            }[s]
            for s in sector
        ]
    )

    # Target portfolio default rate roughly 20–30%.
    latent = np.clip(rng.beta(1.8, 5.5, size=n_smes) + size_risk + age_risk + sector_risk, 0.03, 0.75)
    credit_default = (rng.random(n_smes) < latent).astype(int)

    return pd.DataFrame(
        {
            "sme_id": [f"SME-{i:04d}" for i in range(1, n_smes + 1)],
            "business_name": [f"SME Enterprise {i:04d}" for i in range(1, n_smes + 1)],
            "sector": sector,
            "region": rng.choice(REGIONS, size=n_smes),
            "enterprise_size": size_factor,
            "account_age_months": account_ages,
            "latent_default_prob": latent,
            "credit_default": credit_default,
        }
    )


def generate_dataset(
    n_smes: int = 250,
    n_transactions: int = 5000,
    seed: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    smes = _sme_profiles(n_smes, rng)

    sme_ids = smes["sme_id"].to_numpy()
    latent = smes.set_index("sme_id")["latent_default_prob"]
    account_age = smes.set_index("sme_id")["account_age_months"]
    defaults = smes.set_index("sme_id")["credit_default"]

    chosen = rng.choice(sme_ids, size=n_transactions, replace=True)
    start = pd.Timestamp("2023-01-01")
    order_dates = start + pd.to_timedelta(rng.integers(0, 900, size=n_transactions), unit="D")

    risk = latent.loc[chosen].to_numpy()
    is_defaulter = defaults.loc[chosen].to_numpy()
    ages = account_age.loc[chosen].to_numpy().astype(float)

    # Non-linear behavioural signatures favour ensemble learners:
    # young + delayed payers and low-turnover high-risk firms behave differently.
    young = (ages < 18).astype(float)
    turnover = rng.lognormal(
        mean=13.7 - risk * 0.7 - is_defaulter * 0.35,
        sigma=0.5,
        size=n_transactions,
    )
    fulfillment_days = np.clip(
        rng.normal(
            loc=4 + risk * 7 + is_defaulter * 3 + young * risk * 8,
            scale=3.0,
            size=n_transactions,
        ),
        1,
        60,
    ).astype(float)
    invoice_amount = turnover * rng.uniform(0.15, 0.55, size=n_transactions)

    payment_delay_days = np.clip(
        rng.normal(
            loc=1 + risk * 12 + is_defaulter * 8 + (risk ** 2) * 16 + young * 5,
            scale=5.0,
            size=n_transactions,
        ),
        0,
        90,
    ).astype(int)

    # Interaction: defaults spike when delay and weak turnover coincide.
    weak_turnover = (turnover < np.median(turnover)).astype(float)
    txn_default_chance = np.clip(
        0.01
        + risk * 0.22
        + is_defaulter * 0.15
        + (payment_delay_days / 90.0) * 0.2
        + weak_turnover * risk * 0.18,
        0.005,
        0.75,
    )
    is_default = (rng.random(n_transactions) < txn_default_chance).astype(int)

    miss_idx = rng.choice(n_transactions, size=int(0.04 * n_transactions), replace=False)
    fulfillment_days[miss_idx] = np.nan

    transactions = pd.DataFrame(
        {
            "transaction_id": [f"TXN-{i:06d}" for i in range(1, n_transactions + 1)],
            "sme_id": chosen,
            "counterparty_id": [f"CP-{rng.integers(1, 120):03d}" for _ in range(n_transactions)],
            "order_date": order_dates,
            "invoice_amount_tzs": np.round(invoice_amount, 2),
            "turnover_volume_tzs": np.round(turnover, 2),
            "fulfillment_days": fulfillment_days,
            "payment_delay_days": payment_delay_days,
            "is_default": is_default,
            "channel": rng.choice(
                ["erp", "digital_wallet", "merchant_portal"],
                size=n_transactions,
                p=[0.45, 0.30, 0.25],
            ),
            "account_age_months": account_age.loc[chosen].to_numpy(),
        }
    )

    sme_stats = (
        transactions.groupby("sme_id")
        .agg(
            n_transactions=("transaction_id", "count"),
            txn_default_rate=("is_default", "mean"),
            avg_payment_delay=("payment_delay_days", "mean"),
            total_turnover=("turnover_volume_tzs", "sum"),
        )
        .reset_index()
    )

    smes = smes.merge(sme_stats, on="sme_id", how="left")
    smes["n_transactions"] = smes["n_transactions"].fillna(0).astype(int)
    smes["txn_default_rate"] = smes["txn_default_rate"].fillna(0.0)
    smes["avg_payment_delay"] = smes["avg_payment_delay"].fillna(0.0)
    smes["total_turnover"] = smes["total_turnover"].fillna(0.0)

    return smes, transactions


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic SME supply-chain data")
    parser.add_argument("--n-smes", type=int, default=250)
    parser.add_argument("--n-transactions", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "raw",
    )
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    smes, transactions = generate_dataset(args.n_smes, args.n_transactions, args.seed)

    smes_path = args.output_dir / "smes.csv"
    txn_path = args.output_dir / "transactions.csv"
    smes.to_csv(smes_path, index=False)
    transactions.to_csv(txn_path, index=False)

    print(f"Wrote {len(smes)} SMEs -> {smes_path}")
    print(f"Wrote {len(transactions)} transactions -> {txn_path}")
    print(f"Default rate (SME-level): {smes['credit_default'].mean():.2%}")


if __name__ == "__main__":
    main()
