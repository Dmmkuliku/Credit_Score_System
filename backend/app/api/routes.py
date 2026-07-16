"""REST API for SME / lender portals, scoring, statements, and uploads."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user, require_lender, require_sme
from app.auth.security import (
    hash_password,
    new_session_token,
    utcnow,
    verify_password,
)
from app.db.database import SME, SessionToken, Transaction, User, get_db
from app.services.loan_eligibility import eligibility_payload
from app.services.rescore import rescore_sme
from app.services.scoring import load_metrics, score_single
from app.services.statements import build_statement_csv, import_transactions_csv

router = APIRouter()


class ScoreRequest(BaseModel):
    sme_id: Optional[str] = None
    account_age_months: int = Field(..., ge=1)
    n_transactions: int = Field(..., ge=1)
    transaction_frequency_per_month: float = Field(..., ge=0)
    avg_invoice_amount: float = Field(..., ge=0)
    total_turnover: float = Field(..., ge=0)
    avg_turnover: float = Field(..., ge=0)
    avg_fulfillment_days: float = Field(..., ge=0)
    avg_payment_delay: float = Field(..., ge=0)
    payment_consistency: float = Field(..., ge=0, le=1)
    late_payment_rate: float = Field(..., ge=0, le=1)
    txn_default_rate: float = Field(..., ge=0, le=1)
    unique_counterparties: int = Field(..., ge=0)
    compliance_score: float = Field(..., ge=0, le=1)
    sector: str
    enterprise_size: str
    model_name: Optional[str] = None


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=2)
    role: str = Field(..., pattern="^(sme|lender)$")
    # SME fields
    business_name: Optional[str] = None
    sector: Optional[str] = None
    region: Optional[str] = None
    enterprise_size: Optional[str] = None
    # Lender fields
    institution_name: Optional[str] = None


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5)
    password: str
    role: str = Field(..., pattern="^(sme|lender)$")


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().upper()).strip("-")
    return slug[:24] or "SME"


def _user_public(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "sme_id": user.sme_id,
        "institution_name": user.institution_name,
    }


def _sme_to_dict(sme: SME, *, include_score: bool = True) -> dict:
    eligibility = eligibility_payload(sme)
    base = {
        "sme_id": sme.sme_id,
        "business_name": sme.business_name,
        "sector": sme.sector,
        "region": sme.region,
        "enterprise_size": sme.enterprise_size,
        "account_age_months": sme.account_age_months,
        "credit_default": sme.credit_default,
        "n_transactions": sme.n_transactions,
        "total_turnover": sme.total_turnover,
        "avg_payment_delay": sme.avg_payment_delay,
        "payment_consistency": sme.payment_consistency,
        "compliance_score": sme.compliance_score,
        "late_payment_rate": sme.late_payment_rate,
        "txn_default_rate": sme.txn_default_rate,
        "unique_counterparties": sme.unique_counterparties,
        "eligibility": eligibility,
    }
    if include_score and eligibility["score_ready"]:
        base.update(
            {
                "credit_score": eligibility["credit_score"],
                "default_probability": eligibility["default_probability"],
                "risk_band": eligibility["risk_band"],
                "predicted_loan_amount_tzs": eligibility["predicted_loan_amount_tzs"],
            }
        )
    else:
        base.update(
            {
                "credit_score": None,
                "default_probability": None,
                "risk_band": None,
                "predicted_loan_amount_tzs": None,
            }
        )
    return base


def _txn_to_dict(txn: Transaction) -> dict:
    return {
        "transaction_id": txn.transaction_id,
        "sme_id": txn.sme_id,
        "counterparty_id": txn.counterparty_id,
        "order_date": txn.order_date.isoformat() if txn.order_date else None,
        "invoice_amount_tzs": txn.invoice_amount_tzs,
        "turnover_volume_tzs": txn.turnover_volume_tzs,
        "fulfillment_days": txn.fulfillment_days,
        "payment_delay_days": txn.payment_delay_days,
        "is_default": txn.is_default,
        "channel": txn.channel,
    }


def _monthly_history(db: Session, sme_id: str) -> list[dict]:
    rows = (
        db.query(Transaction)
        .filter(Transaction.sme_id == sme_id)
        .order_by(Transaction.order_date.asc())
        .all()
    )
    buckets: dict[str, dict] = defaultdict(
        lambda: {
            "month": "",
            "transaction_count": 0,
            "total_invoice_tzs": 0.0,
            "total_turnover_tzs": 0.0,
            "avg_payment_delay": 0.0,
            "defaults": 0,
            "_delay_sum": 0.0,
        }
    )
    for txn in rows:
        if not txn.order_date:
            continue
        key = txn.order_date.strftime("%Y-%m")
        bucket = buckets[key]
        bucket["month"] = key
        bucket["transaction_count"] += 1
        bucket["total_invoice_tzs"] += float(txn.invoice_amount_tzs or 0)
        bucket["total_turnover_tzs"] += float(txn.turnover_volume_tzs or 0)
        bucket["_delay_sum"] += float(txn.payment_delay_days or 0)
        bucket["defaults"] += int(txn.is_default or 0)

    history = []
    for key in sorted(buckets.keys()):
        bucket = buckets[key]
        count = bucket["transaction_count"] or 1
        history.append(
            {
                "month": bucket["month"],
                "transaction_count": bucket["transaction_count"],
                "total_invoice_tzs": round(bucket["total_invoice_tzs"], 2),
                "total_turnover_tzs": round(bucket["total_turnover_tzs"], 2),
                "avg_payment_delay": round(bucket["_delay_sum"] / count, 2),
                "defaults": bucket["defaults"],
            }
        )
    return history


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


@router.post("/auth/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="Email already registered")

    sme_id = None
    institution_name = None

    if payload.role == "sme":
        if not payload.business_name:
            raise HTTPException(status_code=400, detail="business_name is required for SME registration")
        base = _slugify(payload.business_name)
        sme_id = f"SME-{base}"
        suffix = 1
        while db.query(SME).filter(SME.sme_id == sme_id).first():
            sme_id = f"SME-{base}-{suffix}"
            suffix += 1
        db.add(
            SME(
                sme_id=sme_id,
                business_name=payload.business_name.strip(),
                sector=payload.sector or "Trade",
                region=payload.region or "Dar es Salaam",
                enterprise_size=payload.enterprise_size or "Micro",
                account_age_months=1,
                credit_default=0,
                credit_score=None,
                default_probability=None,
                risk_band=None,
                n_transactions=0,
                total_turnover=0,
                avg_payment_delay=0,
                payment_consistency=0,
                compliance_score=0,
                late_payment_rate=0,
                txn_default_rate=0,
                unique_counterparties=0,
                predicted_loan_amount=None,
            )
        )
    else:
        institution_name = (payload.institution_name or payload.full_name).strip()

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=payload.role,
        sme_id=sme_id,
        institution_name=institution_name,
        created_at=utcnow(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = new_session_token()
    db.add(
        SessionToken(
            token=token,
            user_id=user.id,
            created_at=utcnow(),
            last_activity=utcnow(),
        )
    )
    db.commit()

    return {
        "token": token,
        "user": _user_public(user),
        "idle_timeout_seconds": 30,
    }


@router.post("/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.role != payload.role:
        raise HTTPException(
            status_code=403,
            detail=f"This account is registered as a {user.role}. Select the correct role to continue.",
        )

    token = new_session_token()
    db.add(
        SessionToken(
            token=token,
            user_id=user.id,
            created_at=utcnow(),
            last_activity=utcnow(),
        )
    )
    db.commit()
    return {
        "token": token,
        "user": _user_public(user),
        "idle_timeout_seconds": 30,
    }


@router.post("/auth/logout")
def logout(
    authorization: str | None = Header(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        db.query(SessionToken).filter(SessionToken.token == token).delete()
    else:
        db.query(SessionToken).filter(SessionToken.user_id == user.id).delete()
    db.commit()
    return {"ok": True, "message": "Logged out"}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    payload = {"user": _user_public(user)}
    if user.role == "sme" and user.sme_id:
        sme = db.query(SME).filter(SME.sme_id == user.sme_id).first()
        if sme:
            payload["sme"] = _sme_to_dict(sme)
    return payload


@router.post("/auth/heartbeat")
def heartbeat(user: User = Depends(get_current_user)):
    """Keep session alive while the client reports activity."""
    return {"ok": True, "user_id": user.id, "idle_timeout_seconds": 30}


# ---------------------------------------------------------------------------
# Public / shared analytics
# ---------------------------------------------------------------------------


@router.get("/health")
def health():
    return {"status": "ok", "service": "sme-credit-risk-api"}


@router.get("/metrics")
def model_metrics(user: User = Depends(get_current_user)):
    metrics = load_metrics()
    if not metrics:
        raise HTTPException(status_code=404, detail="Metrics not found. Train models first.")
    return metrics


@router.get("/overview")
def overview(user: User = Depends(require_lender), db: Session = Depends(get_db)):
    total_smes = db.query(func.count(SME.sme_id)).scalar() or 0
    total_txn = db.query(func.count(Transaction.transaction_id)).scalar() or 0
    scored = db.query(SME).filter(SME.n_transactions >= 5, SME.credit_score.isnot(None)).all()
    avg_score = (
        sum(s.credit_score for s in scored) / len(scored) if scored else 0
    )
    high_risk = sum(1 for s in scored if s.risk_band in {"high", "very_high"})
    by_band: dict[str, int] = defaultdict(int)
    for s in scored:
        by_band[s.risk_band or "unknown"] += 1
    by_sector_map: dict[str, list[int]] = defaultdict(list)
    for s in scored:
        by_sector_map[s.sector or "Unknown"].append(int(s.credit_score))

    return {
        "total_smes": total_smes,
        "total_transactions": total_txn,
        "scored_smes": len(scored),
        "average_credit_score": round(float(avg_score), 1),
        "high_risk_smes": high_risk,
        "risk_distribution": dict(by_band),
        "sector_scores": [
            {
                "sector": sector,
                "avg_credit_score": round(sum(scores) / len(scores), 1),
                "count": len(scores),
            }
            for sector, scores in sorted(by_sector_map.items())
        ],
        "model": load_metrics().get("best_model"),
    }


@router.get("/smes")
def list_smes(
    q: Optional[str] = None,
    risk_band: Optional[str] = None,
    sector: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(require_lender),
    db: Session = Depends(get_db),
):
    query = db.query(SME)
    if q:
        like = f"%{q}%"
        query = query.filter((SME.sme_id.ilike(like)) | (SME.business_name.ilike(like)))
    if risk_band:
        query = query.filter(SME.risk_band == risk_band)
    if sector:
        query = query.filter(SME.sector == sector)

    total = query.count()
    rows = (
        query.order_by(SME.credit_score.is_(None), SME.credit_score.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "items": [_sme_to_dict(r) for r in rows],
    }


@router.get("/smes/{sme_id}")
def get_sme(
    sme_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role == "sme" and user.sme_id != sme_id:
        raise HTTPException(status_code=403, detail="SMEs can only view their own profile")

    sme = db.query(SME).filter(SME.sme_id == sme_id).first()
    if not sme:
        raise HTTPException(status_code=404, detail="SME not found")
    recent = (
        db.query(Transaction)
        .filter(Transaction.sme_id == sme_id)
        .order_by(Transaction.order_date.desc())
        .limit(20)
        .all()
    )
    return {
        "sme": _sme_to_dict(sme),
        "recent_transactions": [_txn_to_dict(t) for t in recent],
        "monthly_history": _monthly_history(db, sme_id),
    }


@router.get("/smes/{sme_id}/monthly")
def sme_monthly(
    sme_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role == "sme" and user.sme_id != sme_id:
        raise HTTPException(status_code=403, detail="SMEs can only view their own history")
    sme = db.query(SME).filter(SME.sme_id == sme_id).first()
    if not sme:
        raise HTTPException(status_code=404, detail="SME not found")
    return {
        "sme_id": sme_id,
        "business_name": sme.business_name,
        "months": _monthly_history(db, sme_id),
    }


@router.get("/smes/{sme_id}/statement.csv")
def download_statement(
    sme_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role == "sme" and user.sme_id != sme_id:
        raise HTTPException(status_code=403, detail="SMEs can only download their own statement")
    sme = db.query(SME).filter(SME.sme_id == sme_id).first()
    if not sme:
        raise HTTPException(status_code=404, detail="SME not found")
    rows = (
        db.query(Transaction)
        .filter(Transaction.sme_id == sme_id)
        .order_by(Transaction.order_date.asc())
        .all()
    )
    csv_text = build_statement_csv(rows)
    filename = f"estatement_{sme_id}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/transactions")
def list_transactions(
    sme_id: Optional[str] = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role == "sme":
        sme_id = user.sme_id
    if not sme_id:
        raise HTTPException(status_code=400, detail="sme_id is required")

    query = db.query(Transaction).filter(Transaction.sme_id == sme_id)
    total = query.count()
    rows = (
        query.order_by(Transaction.order_date.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {"total": total, "items": [_txn_to_dict(t) for t in rows]}


@router.post("/sme/upload-transactions")
async def upload_transactions(
    file: UploadFile = File(...),
    user: User = Depends(require_sme),
    db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a .csv file")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    try:
        result = import_transactions_csv(db, user.sme_id, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sme = db.query(SME).filter(SME.sme_id == user.sme_id).first()
    return {
        **result,
        "sme": _sme_to_dict(sme) if sme else None,
    }


@router.get("/sme/dashboard")
def sme_dashboard(user: User = Depends(require_sme), db: Session = Depends(get_db)):
    sme = db.query(SME).filter(SME.sme_id == user.sme_id).first()
    if not sme:
        raise HTTPException(status_code=404, detail="SME profile not found")
    recent = (
        db.query(Transaction)
        .filter(Transaction.sme_id == sme.sme_id)
        .order_by(Transaction.order_date.desc())
        .limit(25)
        .all()
    )
    return {
        "user": _user_public(user),
        "sme": _sme_to_dict(sme),
        "recent_transactions": [_txn_to_dict(t) for t in recent],
        "monthly_history": _monthly_history(db, sme.sme_id),
    }


@router.get("/lender/dashboard")
def lender_dashboard(user: User = Depends(require_lender), db: Session = Depends(get_db)):
    overview_data = overview(user=user, db=db)
    top = (
        db.query(SME)
        .filter(SME.n_transactions >= 5, SME.credit_score.isnot(None))
        .order_by(SME.credit_score.desc())
        .limit(8)
        .all()
    )
    return {
        "user": _user_public(user),
        "overview": overview_data,
        "top_smes": [_sme_to_dict(s) for s in top],
    }


@router.post("/score")
def score_sme(payload: ScoreRequest, user: User = Depends(get_current_user)):
    try:
        result = score_single(payload.model_dump(exclude={"model_name"}), model_name=payload.model_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.post("/smes/{sme_id}/rescore")
def rescore_endpoint(
    sme_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role == "sme" and user.sme_id != sme_id:
        raise HTTPException(status_code=403, detail="Forbidden")
    sme = rescore_sme(db, sme_id)
    if not sme:
        raise HTTPException(status_code=404, detail="SME not found")
    return _sme_to_dict(sme)
