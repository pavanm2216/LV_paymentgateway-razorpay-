import uuid as uuid_pkg
from sqlalchemy import Column, Integer, String, BigInteger, Boolean, DateTime, ForeignKey, Numeric, Text, func, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class CLUser(Base):
    __tablename__ = "CL_Users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid_pkg.uuid4)
    full_name = Column(String, nullable=False)
    email = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    password_hash = Column(String, nullable=True)
    role = Column(String, default="client")
    role_group = Column(String, nullable=True)
    otp_code = Column(String, nullable=True)
    otp_expiry = Column(DateTime, nullable=True)
    is_phone_verified = Column(Boolean, default=False)
    refresh_token = Column(String, nullable=True)
    active_plan_code = Column(String, nullable=True)
    subscription_status = Column(String, nullable=True)
    subscription_start_date = Column(DateTime, nullable=True)
    subscription_end_date = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    otp_expires_at_ms = Column(BigInteger, nullable=True)
    registration_user_id = Column(UUID(as_uuid=True), nullable=True)
    account_review_status = Column(String, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_by = Column(Text, nullable=True)

    memberships = relationship("UserMembership", back_populates="user", foreign_keys="UserMembership.user_id")
    transactions = relationship("PaymentTransaction", back_populates="user", foreign_keys="PaymentTransaction.user_id")


class MembershipPlan(Base):
    __tablename__ = "CL_MembershipPlans"

    id = Column(Integer, primary_key=True, index=True)
    plan_code = Column(String, unique=True, nullable=False, index=True)
    plan_name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    amount = Column(Integer, nullable=False)  # in paise
    duration_days = Column(Integer, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())

    memberships = relationship("UserMembership", back_populates="plan")
    transactions = relationship("PaymentTransaction", back_populates="plan")


class PaymentOrder(Base):
    __tablename__ = "CL_PaymentOrders"

    id = Column(Integer, primary_key=True, index=True)
    user_email = Column(String, nullable=False)
    order_id = Column(String, unique=True, nullable=False, index=True)
    plan = Column(String, nullable=False)
    amount = Column(Integer, nullable=False)
    cf_order_id = Column(String, nullable=True)
    cf_payment_id = Column(String, nullable=True)
    razorpay_order_id = Column(String, nullable=True, index=True)
    razorpay_payment_id = Column(String, nullable=True)
    payment_session_id = Column(String, nullable=True)
    razorpay_payment_link_id = Column(String, nullable=True)
    payment_status = Column(String, default="PENDING")
    order_status = Column(String, default="PENDING")
    is_paid = Column(Boolean, default=False)
    failure_reason = Column(Text, nullable=True)
    refund_status = Column(String, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    paid_at = Column(DateTime, nullable=True)


class PaymentTransaction(Base):
    __tablename__ = "CL_PaymentTransactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("CL_Users.id"), nullable=False)
    plan_id = Column(Integer, ForeignKey("CL_MembershipPlans.id"), nullable=False)
    order_id = Column(String, nullable=False)
    cashfree_order_id = Column(String, nullable=True)
    cashfree_payment_id = Column(String, nullable=True)
    payment_session_id = Column(String, nullable=True)
    amount = Column(Numeric, nullable=False)
    currency = Column(String, default="INR")
    payment_status = Column(String, default="PENDING")
    payment_method = Column(String, nullable=True)
    payment_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    refund_status = Column(String, nullable=True)
    refunded_amount = Column(Numeric, nullable=True)

    user = relationship("CLUser", back_populates="transactions")
    plan = relationship("MembershipPlan", back_populates="transactions")
    refunds = relationship("PaymentRefund", back_populates="transaction")


class WebhookEvent(Base):
    __tablename__ = "CL_WebhookEvents"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String, unique=True, nullable=False, index=True)
    event_type = Column(String, nullable=False)
    processed_at = Column(DateTime, server_default=func.now())


class PaymentRefund(Base):
    __tablename__ = "CL_PaymentRefunds"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(Integer, ForeignKey("CL_PaymentTransactions.id"), nullable=False)
    order_id = Column(String, nullable=False)
    refund_id = Column(String, nullable=True)
    cf_refund_id = Column(String, nullable=True)
    cf_payment_id = Column(String, nullable=True)
    refund_amount = Column(Numeric, nullable=False)
    refund_status = Column(String, nullable=True)
    refund_note = Column(String, nullable=True)
    refund_speed = Column(String, nullable=True)
    processed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    transaction = relationship("PaymentTransaction", back_populates="refunds")


class UserMembership(Base):
    __tablename__ = "CL_UserMemberships"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("CL_Users.id"), nullable=False)
    plan_id = Column(Integer, ForeignKey("CL_MembershipPlans.id"), nullable=False)
    order_id = Column(String, nullable=True)
    status = Column(String, default="ACTIVE")
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    activated_at = Column(DateTime, nullable=True)
    is_current = Column(Boolean, default=True)

    user = relationship("CLUser", back_populates="memberships")
    plan = relationship("MembershipPlan", back_populates="memberships")
