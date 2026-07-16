# VuliScore — SME Value Chain Credit Risk Platform

Machine learning-based credit risk assessment for SME value chain financing in Tanzania.

This prototype implements the Group 15 proposal stack plus role-based SME / lender portals:

- **Backend analytical core (Python):** preprocessing, feature engineering, Logistic Regression + Random Forest, FastAPI scoring service, SQLite storage
- **Frontend dashboards (Vite):** separate SME and lender workspaces with auth, credit scores, monthly history, CSV upload, and e-statements

## Features

1. **SME / Lender auth** — register or login with an explicit role; each role gets a different dashboard
2. **Logout + idle auto-logout** — manual logout, plus automatic sign-out after **30 seconds** of inactivity
3. **Credit score after 5+ transactions** — score stays locked until enough history exists, then the system predicts financing capacity (TZS)
4. **Monthly historical transactions** — visible to the SME and to lenders reviewing that SME
5. **E-statement (CSV)** — downloadable transaction statement for an SME
6. **CSV upload** — SMEs upload transaction CSVs; the platform captures rows and rescored eligibility

## Quick start

### 1. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/bootstrap.py          # generate data, train models, seed DB + demo users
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

### Demo accounts

| Role   | Email           | Password |
|--------|-----------------|----------|
| SME    | `sme@demo.tz`   | `demo1234` |
| Lender | `lender@demo.tz`| `demo1234` |

## Project structure

```text
backend/
  scripts/generate_synthetic_data.py   # Tanzanian SME supply-chain sample data
  scripts/bootstrap.py                 # end-to-end pipeline runner
  ml/                                  # preprocess, features, train, evaluate
  app/api/routes.py                    # auth + SME/lender REST endpoints
  app/auth/                            # sessions, password hashing, role guards
  app/services/                        # scoring, loan eligibility, CSV statements
frontend/                              # Vite portals (VuliScore)
reports/model_performance.md           # validation write-up (generated)
```

## API highlights

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/auth/register` | Register as SME or lender |
| POST | `/api/auth/login` | Login with role selection |
| POST | `/api/auth/logout` | End session |
| GET | `/api/sme/dashboard` | SME workspace payload |
| POST | `/api/sme/upload-transactions` | SME CSV transaction upload |
| GET | `/api/lender/dashboard` | Lender portfolio snapshot |
| GET | `/api/smes/{id}/monthly` | Monthly historical aggregates |
| GET | `/api/smes/{id}/statement.csv` | E-statement download |
| GET | `/api/overview` | Lender portfolio KPIs |
| POST | `/api/score` | Score a feature payload on demand |

## Credit score & loan prediction

- A credit score is shown only when an SME has **at least 5 transactions**
- Predicted financing capacity uses turnover, credit score, and risk band to estimate working-capital eligibility in TZS
- Uploading additional CSV transactions recalculates features, score, and predicted amount

## Modelling approach

1. Clean raw transaction logs (missing fulfillment days, outlier clipping)
2. Engineer SME features: payment consistency, turnover, fulfillment delay, compliance, counterparty diversity, account age, sector, enterprise size
3. Train/compare Logistic Regression vs Random Forest
4. Validate with stratified split + cross-validation metrics
5. Serve dynamic credit scores (0–1000) and risk bands via API/dashboard

## Notes

- Sample data is **synthetic but structure-faithful** to the proposal fields. Replace `backend/data/raw/*.csv` with partner ERP/wallet extracts and re-run `python scripts/bootstrap.py`.
- Idle timeout is intentionally short (30 seconds) as specified for this build.
- Prototype stage — not a production lending decision system.
