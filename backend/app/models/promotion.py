from datetime import datetime
from decimal import Decimal
from typing import Optional
from sqlalchemy import Column, Index, Numeric, UniqueConstraint
from sqlmodel import Field, SQLModel


class Promotion(SQLModel, table=True):
    """
    Promociones, descuentos y cupones vinculados al CRM Multi-Tenant.
    Soporta porcentaje o monto fijo en COP, monto mínimo y segmentación de clientes.
    """

    __tablename__ = "promotions"
    __table_args__ = (
        UniqueConstraint("company_id", "code", name="uq_promotion_code_company"),
        Index("idx_promotions_company_active", "company_id", "is_active"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="companies.id", index=True, nullable=False)

    code: str = Field(max_length=40, index=True, description="Código de cupón o promo (ej. CHOLADO15)")
    name: str = Field(max_length=150)
    description: Optional[str] = Field(default=None, max_length=300)

    # percentage | fixed
    discount_type: str = Field(default="percentage", max_length=20)
    discount_value: Decimal = Field(default=Decimal("0.00"), sa_column=Column(Numeric(12, 2), nullable=False))

    min_order_amount: Decimal = Field(default=Decimal("0.00"), sa_column=Column(Numeric(12, 2), nullable=False))
    max_discount_amount: Optional[Decimal] = Field(default=None, sa_column=Column(Numeric(12, 2), nullable=True))

    # all | vip | recurrent | at_risk | new
    target_segment: str = Field(default="all", max_length=30)
    min_loyalty_orders: int = Field(default=0)

    usage_limit: Optional[int] = Field(default=None)
    times_used: int = Field(default=0)

    starts_at: Optional[datetime] = Field(default=None)
    ends_at: Optional[datetime] = Field(default=None)
    is_active: bool = Field(default=True)

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default=None)
