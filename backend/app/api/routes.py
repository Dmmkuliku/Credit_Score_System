"""REST API for SME credit risk dashboard and scoring."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.database import SME, Transaction, get_db
from app.services.scoring import load_metrics, score_single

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


@router.get("/health")
def health():
    return {"status": "ok", "service": "sme-credit-risk-api"}


@router.get("/metrics")
def model_metrics():
    metrics = load_metrics()
    if not metrics:
        raise HTTPException(status_code=404, detail="Metrics not found. Train models first.")
    return metrics


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    total_smes = db.query(func.count(SME.sme_id)).scalar() or 0
    total_txn = db.query(func.count(Transaction.transaction_id)).scalar() or 0
    avg_score = db.query(func.avg(SME.credit_score)).scalar() or 0
    high_risk = (
        db.query(func.count(SME.sme_id))
        .filter(SME.risk_band.in_(["high", "very_high"]))
        .scalar()
        or 0
    )
    by_band = (
        db.query(SME.risk_band, func.count(SME.sme_id))
        .group_by(SME.risk_band)
        .all()
    )
    by_sector = (
        db.query(SME.sector, func.avg(SME.credit_score), func.count(SME.sme_id))
        .group_by(SME.sector)
        .all()
    )
    return {
        "total_smes": total_smes,
        "total_transactions": total_txn,
        "average_credit_score": round(float(avg_score), 1),
        "high_risk_smes": high_risk,
        "risk_distribution": {band or "unknown": count for band, count in by_band},
        "sector_scores": [
            {
                "sector": sector,
                "avg_credit_score": round(float(avg or 0), 1),
                "count": count,
            }
            for sector, avg, count in by_sector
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
        query.order_by(SME.credit_score.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "items": [_sme_to_dict(r) for r in rows],
    }


@router.get("/smes/{sme_id}")
def get_sme(sme_id: str, db: Session = Depends(get_db)):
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
    }


@router.get("/transactions")
def list_transactions(
    sme_id: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Transaction)
    if sme_id:
        query = query.filter(Transaction.sme_id == sme_id)
    total = query.count()
    rows = (
        query.order_by(Transaction.order_date.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {"total": total, "items": [_txn_to_dict(t) for t in rows]}


@router.post("/score")
def score_sme(payload: ScoreRequest):
    try:
        result = score_single(payload.model_dump(exclude={"model_name"}), model_name=payload.model_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


def _sme_to_dict(sme: SME) -> dict:
    return {
        "sme_id": sme.sme_id,
        "business_name": sme.business_name,
        "sector": sme.sector,
        "region": sme.region,
        "enterprise_size": sme.enterprise_size,
        "account_age_months": sme.account_age_months,
        "credit_default": sme.credit_default,
        "credit_score": sme.credit_score,
        "default_probability": sme.default_probability,
        "risk_band": sme.risk_band,
        "n_transactions": sme.n_transactions,
        "total_turnover": sme.total_turnover,
        "avg_payment_delay": sme.avg_payment_delay,
        "payment_consistency": sme.payment_consistency,
        "compliance_score": sme.compliance_score,
        "late_payment_rate": sme.late_payment_rate,
        "txn_default_rate": sme.txn_default_rate,
        "unique_counterparties": sme.unique_counterparties,
    }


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
