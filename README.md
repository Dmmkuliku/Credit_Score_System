# VuliScore — SME Value Chain Credit Risk Platform

Machine learning-based credit risk assessment for SME value chain financing in Tanzania.

Prototype stack from the Group 15 project proposal:

- **Backend analytical core (Python):** preprocessing, feature engineering, Logistic Regression + Random Forest, FastAPI scoring service, SQLite storage
- **Frontend dashboard (Vite):** interactive portal for credit scores, risk bands, transactions, and model validation metrics

## Quick start

### 1. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/bootstrap.py          # generate data, train models, seed DB
uvicorn app.main:app --reload --port 8000
```

API docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Dashboard: [http://127.0.0.1:5173](http://127.0.0.1:5173)

## Project structure

```text
backend/
  scripts/generate_synthetic_data.py   # Tanzanian SME supply-chain sample data
  scripts/bootstrap.py                 # end-to-end pipeline runner
  ml/preprocess.py                     # cleaning, imputation, outlier handling
  ml/features.py                       # SME-level behavioural features
  ml/train.py                          # LR vs RF training + evaluation
  ml/evaluate.py                       # Accuracy, Precision, Recall, F1, ROC-AUC
  app/main.py                          # FastAPI entrypoint
  app/api/routes.py                    # REST endpoints
frontend/                              # Vite dashboard (VuliScore)
reports/model_performance.md           # validation write-up (generated)
```

## Modelling approach

1. Clean raw transaction logs (missing fulfillment days, outlier clipping)
2. Engineer SME features: payment consistency, turnover, fulfillment delay, compliance, counterparty diversity, account age, sector, enterprise size
3. Train/compare:
   - **Logistic Regression** (classical baseline)
   - **Random Forest** (ensemble primary model)
4. Validate with 80/20 stratified split + 5-fold CV using Accuracy, Precision, Recall, F1, ROC-AUC
5. Serve dynamic credit scores (0–1000) and risk bands via API/dashboard

## API highlights

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/overview` | Portfolio KPIs and risk distribution |
| GET | `/api/smes` | Searchable SME register |
| GET | `/api/smes/{id}` | Score drivers + recent transactions |
| GET | `/api/transactions` | Transaction feed |
| GET | `/api/metrics` | Model comparison metrics |
| POST | `/api/score` | Score a feature payload on demand |

## Notes

- Sample data is **synthetic but structure-faithful** to the proposal fields (orders, fulfillment, payment delays, defaults, turnover, account age). Replace `backend/data/raw/*.csv` with partner ERP/wallet extracts and re-run `python scripts/bootstrap.py`.
- All modelling inputs are anonymized SME identifiers (no PII).
- Prototype stage — not a production lending decision system.
