"""SQLite persistence for users, SMEs, transactions, and sessions."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "credit_risk.db"

engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(String, nullable=False)  # sme | lender
    sme_id = Column(String, ForeignKey("smes.sme_id"), nullable=True, index=True)
    institution_name = Column(String, nullable=True)
    created_at = Column(DateTime)


class SessionToken(Base):
    __tablename__ = "session_tokens"

    token = Column(String, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime)
    last_activity = Column(DateTime)


class SME(Base):
    __tablename__ = "smes"

    sme_id = Column(String, primary_key=True, index=True)
    business_name = Column(String, nullable=False)
    sector = Column(String)
    region = Column(String)
    enterprise_size = Column(String)
    account_age_months = Column(Integer)
    credit_default = Column(Integer, default=0)
    credit_score = Column(Integer)
    default_probability = Column(Float)
    risk_band = Column(String)
    n_transactions = Column(Integer)
    total_turnover = Column(Float)
    avg_payment_delay = Column(Float)
    payment_consistency = Column(Float)
    compliance_score = Column(Float)
    late_payment_rate = Column(Float)
    txn_default_rate = Column(Float)
    unique_counterparties = Column(Integer)
    predicted_loan_amount = Column(Float)


class Transaction(Base):
    __tablename__ = "transactions"

    transaction_id = Column(String, primary_key=True, index=True)
    sme_id = Column(String, index=True)
    counterparty_id = Column(String)
    order_date = Column(DateTime)
    invoice_amount_tzs = Column(Float)
    turnover_volume_tzs = Column(Float)
    fulfillment_days = Column(Float)
    payment_delay_days = Column(Integer)
    is_default = Column(Integer)
    channel = Column(String)
    account_age_months = Column(Integer)


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
