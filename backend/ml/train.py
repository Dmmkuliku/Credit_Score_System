"""Train Logistic Regression (baseline) and Random Forest (ensemble) models."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline

from features import build_preprocessor, engineer_sme_features, model_matrix
from preprocess import clean_smes, clean_transactions
from evaluate import compute_metrics, save_metrics_report


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
ARTIFACTS_DIR = ROOT / "artifacts"


def load_raw() -> tuple[pd.DataFrame, pd.DataFrame]:
    smes = pd.read_csv(RAW_DIR / "smes.csv")
    transactions = pd.read_csv(RAW_DIR / "transactions.csv")
    return clean_smes(smes), clean_transactions(transactions)


def build_pipelines() -> dict[str, Pipeline]:
    return {
        "logistic_regression": Pipeline(
            steps=[
                ("preprocess", build_preprocessor()),
                (
                    "model",
                    LogisticRegression(
                        max_iter=2000,
                        class_weight="balanced",
                        random_state=42,
                    ),
                ),
            ]
        ),
        "random_forest": Pipeline(
            steps=[
                ("preprocess", build_preprocessor()),
                (
                    "model",
                    RandomForestClassifier(
                        n_estimators=200,
                        max_depth=12,
                        min_samples_leaf=3,
                        class_weight="balanced_subsample",
                        random_state=42,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
    }


def train_and_evaluate(
    test_size: float = 0.2,
    seed: int = 42,
) -> dict:
    smes, transactions = load_raw()
    features = engineer_sme_features(smes, transactions)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    features.to_csv(PROCESSED_DIR / "sme_features.csv", index=False)

    X, y = model_matrix(features)
    assert y is not None

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=seed,
        stratify=y,
    )

    pipelines = build_pipelines()
    results: dict = {
        "dataset": {
            "n_smes": int(len(features)),
            "n_transactions": int(len(transactions)),
            "default_rate": float(y.mean()),
            "train_size": int(len(X_train)),
            "test_size": int(len(X_test)),
            "features": list(X.columns),
        },
        "models": {},
    }

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    scoring = ["accuracy", "precision", "recall", "f1", "roc_auc"]

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    best_model_name = None
    best_auc = -1.0

    for name, pipe in pipelines.items():
        cv_scores = cross_validate(pipe, X_train, y_train, cv=cv, scoring=scoring)
        pipe.fit(X_train, y_train)
        proba = pipe.predict_proba(X_test)[:, 1]
        preds = (proba >= 0.5).astype(int)
        metrics = compute_metrics(y_test, preds, proba)

        model_path = ARTIFACTS_DIR / f"{name}.joblib"
        joblib.dump(pipe, model_path)

        results["models"][name] = {
            "test_metrics": metrics,
            "cv_means": {m: float(cv_scores[f"test_{m}"].mean()) for m in scoring},
            "artifact": str(model_path.name),
        }

        results["models"][name]["selection_score"] = metrics["roc_auc"]
        if metrics["roc_auc"] > best_auc:
            best_auc = metrics["roc_auc"]
            best_model_name = name

    results["best_model"] = best_model_name

    # Persist a scoring-ready feature table with predictions from the best model.
    best_pipe = joblib.load(ARTIFACTS_DIR / f"{best_model_name}.joblib")
    scored = features.copy()
    scored["default_probability"] = best_pipe.predict_proba(X)[:, 1]
    scored["risk_band"] = scored["default_probability"].apply(_risk_band)
    scored["credit_score"] = (1000 * (1 - scored["default_probability"])).round().astype(int)
    scored.to_csv(PROCESSED_DIR / "sme_scored.csv", index=False)

    metrics_path = ARTIFACTS_DIR / "metrics.json"
    save_metrics_report(results, metrics_path)

    # Human-readable report for the academic deliverable.
    report_path = ROOT.parent / "reports" / "model_performance.md"
    write_markdown_report(results, report_path)

    print(json.dumps(results, indent=2))
    print(f"\nBest model: {best_model_name} (ROC-AUC={best_auc:.4f})")
    return results


def _risk_band(prob: float) -> str:
    if prob < 0.25:
        return "low"
    if prob < 0.50:
        return "moderate"
    if prob < 0.75:
        return "high"
    return "very_high"


def write_markdown_report(results: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Model Performance Validation Report",
        "",
        "SME Value Chain Credit Risk Assessment — Tanzania prototype",
        "",
        "## Dataset",
        "",
        f"- SMEs modelled: **{results['dataset']['n_smes']}**",
        f"- Transactions used: **{results['dataset']['n_transactions']}**",
        f"- SME-level default rate: **{results['dataset']['default_rate']:.2%}**",
        f"- Train/test split: **{results['dataset']['train_size']} / {results['dataset']['test_size']}** (80/20 stratified)",
        "",
        "## Models Compared",
        "",
        "| Model | Accuracy | Precision | Recall | F1 | ROC-AUC |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, payload in results["models"].items():
        m = payload["test_metrics"]
        label = name.replace("_", " ").title()
        lines.append(
            f"| {label} | {m['accuracy']:.3f} | {m['precision']:.3f} | "
            f"{m['recall']:.3f} | {m['f1']:.3f} | {m['roc_auc']:.3f} |"
        )

    best = results["best_model"].replace("_", " ").title()
    lines.extend(
        [
            "",
            f"**Selected production model:** {best}",
            "",
            "## Cross-Validation (5-fold means on training set)",
            "",
        ]
    )
    for name, payload in results["models"].items():
        cv = payload["cv_means"]
        lines.append(f"### {name.replace('_', ' ').title()}")
        lines.append("")
        for metric, value in cv.items():
            lines.append(f"- {metric}: `{value:.3f}`")
        lines.append("")

    lines.extend(
        [
            "## Interpretation",
            "",
            "Logistic Regression establishes a linear baseline for credit risk classification.",
            "Random Forest captures non-linear supply-chain behavioural patterns",
            "(payment consistency, fulfillment delays, turnover, counterparty diversity).",
            "Industry-standard metrics (Accuracy, Precision, Recall, F1, ROC-AUC) are used",
            "to support an objective comparison aligned with the project methodology.",
            "",
            "## Analytical Constraints",
            "",
            "- Prototype uses synthetic but structure-faithful Tanzanian SME supply-chain data",
            "  (real ERP/wallet feeds can replace `backend/data/raw` without API changes).",
            "- Model remains at prototype stage; deployment should include fairness monitoring",
            "  and explainability reviews before live lending decisions.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train SME credit risk models")
    parser.add_argument("--test-size", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    train_and_evaluate(test_size=args.test_size, seed=args.seed)


if __name__ == "__main__":
    main()
