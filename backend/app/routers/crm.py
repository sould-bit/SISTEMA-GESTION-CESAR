"""
Router CRM, Analítica de Retención (RFM) y Promociones / Descuentos.
"""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth_deps import get_current_user
from app.core.permissions import require_permission
from app.database import get_session
from app.models.promotion import Promotion
from app.models.user import User
from app.services.crm_service import CrmService
from app.services.customer_service import CustomerService

router = APIRouter(prefix="/crm", tags=["CRM & Promotions"])


class CustomerUpdatePayload(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    notes: Optional[str] = None
    tags: Optional[str] = None


class PromotionCreatePayload(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(default=None, max_length=300)
    discount_type: str = Field(default="percentage", pattern="^(percentage|fixed)$")
    discount_value: Decimal = Field(..., gt=0)
    min_order_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    max_discount_amount: Optional[Decimal] = Field(default=None, gt=0)
    target_segment: str = Field(default="all", pattern="^(all|vip|recurrent|at_risk|new)$")
    min_loyalty_orders: int = Field(default=0, ge=0)
    usage_limit: Optional[int] = Field(default=None, gt=0)
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    is_active: bool = True


class PromotionUpdatePayload(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    description: Optional[str] = Field(default=None, max_length=300)
    discount_value: Optional[Decimal] = Field(default=None, gt=0)
    min_order_amount: Optional[Decimal] = Field(default=None, ge=0)
    max_discount_amount: Optional[Decimal] = Field(default=None, gt=0)
    target_segment: Optional[str] = Field(default=None, pattern="^(all|vip|recurrent|at_risk|new)$")
    min_loyalty_orders: Optional[int] = Field(default=None, ge=0)
    usage_limit: Optional[int] = Field(default=None, gt=0)
    ends_at: Optional[datetime] = None
    is_active: Optional[bool] = None


class PromotionValidatePayload(BaseModel):
    code: str
    subtotal: Decimal = Field(..., ge=0)
    customer_id: Optional[int] = None


@router.get("/analytics")
@require_permission("customers.read")
async def get_crm_analytics(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Métricas ejecutivas de retención, segmentos RFM, top clientes y recomendaciones."""
    return await CrmService(session).get_crm_analytics(current_user.company_id)


@router.get("/customers")
@require_permission("customers.read")
async def list_crm_customers(
    segment: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Lista clientes enriquecidos con LTV, visitas, producto favorito, puntos y segmento RFM."""
    return await CrmService(session).list_customers_enriched(
        company_id=current_user.company_id,
        segment=segment,
        search=search,
        limit=limit,
    )


@router.get("/customers/{customer_id}")
@require_permission("customers.read")
async def get_crm_customer_detail(
    customer_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Perfil 360 del cliente con historial reciente de órdenes y descuentos."""
    return await CrmService(session).get_customer_detail(current_user.company_id, customer_id)


@router.patch("/customers/{customer_id}")
@require_permission("customers.create")
async def update_crm_customer(
    customer_id: int,
    payload: CustomerUpdatePayload,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Actualiza notas, etiquetas o datos de contacto de un cliente."""
    updated = await CustomerService(session).update_customer(
        customer_id=customer_id,
        company_id=current_user.company_id,
        **payload.model_dump(exclude_unset=True),
    )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")
    return await CrmService(session).get_customer_detail(current_user.company_id, customer_id)


@router.get("/promotions", response_model=List[Promotion])
@require_permission("customers.read")
async def list_promotions(
    active_only: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Lista promociones y cupones de la empresa."""
    return await CrmService(session).list_promotions(
        company_id=current_user.company_id, active_only=active_only
    )


@router.post("/promotions", response_model=Promotion, status_code=status.HTTP_201_CREATED)
@require_permission("products.update")
async def create_promotion(
    payload: PromotionCreatePayload,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Crea una nueva promoción o cupón segmentado."""
    return await CrmService(session).create_promotion(
        company_id=current_user.company_id,
        data=payload.model_dump(),
    )


@router.patch("/promotions/{promotion_id}", response_model=Promotion)
@require_permission("products.update")
async def update_promotion(
    promotion_id: int,
    payload: PromotionUpdatePayload,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Activa/desactiva o edita parámetros de una promoción."""
    return await CrmService(session).update_promotion(
        company_id=current_user.company_id,
        promotion_id=promotion_id,
        updates=payload.model_dump(exclude_unset=True),
    )


@router.post("/promotions/validate")
@require_permission("orders.create")
async def validate_promotion_for_pos(
    payload: PromotionValidatePayload,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Valida en vivo un código promocional en el POS antes de crear el pedido."""
    promo, discount = await CrmService(session).evaluate_promotion(
        company_id=current_user.company_id,
        code=payload.code,
        subtotal=payload.subtotal,
        customer_id=payload.customer_id,
    )
    return {
        "valid": True,
        "promotion_id": promo.id,
        "code": promo.code,
        "name": promo.name,
        "discount_type": promo.discount_type,
        "discount_value": float(promo.discount_value),
        "discount_amount": float(discount),
        "new_subtotal": float(max(Decimal("0.00"), payload.subtotal - discount)),
    }
