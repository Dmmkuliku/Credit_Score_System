# Model Performance Validation Report

SME Value Chain Credit Risk Assessment — Tanzania prototype

## Dataset

- SMEs modelled: **250**
- Transactions used: **5000**
- SME-level default rate: **25.60%**
- Train/test split: **200 / 50** (80/20 stratified)

## Models Compared

| Model | Accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| Logistic Regression | 0.820 | 0.591 | 1.000 | 0.743 | 0.954 |
| Random Forest | 0.900 | 0.750 | 0.923 | 0.828 | 0.977 |

**Selected production model:** Random Forest

## Cross-Validation (5-fold means on training set)

### Logistic Regression

- accuracy: `0.930`
- precision: `0.820`
- recall: `0.945`
- f1: `0.874`
- roc_auc: `0.984`

### Random Forest

- accuracy: `0.950`
- precision: `0.888`
- recall: `0.944`
- f1: `0.908`
- roc_auc: `0.975`

## Interpretation

Logistic Regression establishes a linear baseline for credit risk classification.
Random Forest captures non-linear supply-chain behavioural patterns
(payment consistency, fulfillment delays, turnover, counterparty diversity).
Industry-standard metrics (Accuracy, Precision, Recall, F1, ROC-AUC) are used
to support an objective comparison aligned with the project methodology.

## Analytical Constraints

- Prototype uses synthetic but structure-faithful Tanzanian SME supply-chain data
  (real ERP/wallet feeds can replace `backend/data/raw` without API changes).
- Model remains at prototype stage; deployment should include fairness monitoring
  and explainability reviews before live lending decisions.
