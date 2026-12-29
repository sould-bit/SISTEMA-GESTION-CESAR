from datetime import datetime
from fastapi import APIRouter, Depends, status, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional

from app.database import get_session
from app.services.order_service import OrderService
from app.schemas.order import OrderCreate, OrderRead, OrderUpdateStatus, OrderListResponse
from app.models.order import OrderStatus
from app.models.user import User
from app.auth_deps import get_current_user
from app.core.permissions import require_permission
from app.core.branch_access import validate_branch_access

router = APIRouter(
    prefix="/orders",
    tags=["orders"],
    responses={404: {"description": "Not found"}},
)

@router.get("/", response_model=OrderListResponse)
@require_permission("orders.read")
async def list_orders(
    branch_id: Optional[int] = Query(None),
    status_filter: Optional[OrderStatus] = Query(None, alias="status"),
    delivery_type: Optional[str] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Lista pedidos paginados y filtrables con aislamiento multi-tenant y por sucursal."""
    effective_branch_id = branch_id
    if branch_id is not None:
        await validate_branch_access(branch_id, current_user, session)
    elif current_user.branch_id is not None:
        effective_branch_id = current_user.branch_id

    service = OrderService(session)
    return await service.list_orders(
        company_id=current_user.company_id,
        branch_id=effective_branch_id,
        status_filter=status_filter,
        delivery_type=delivery_type,
        date_from=date_from,
        date_to=date_to,
        search=search,
        page=page,
        page_size=page_size,
    )

@router.post("/", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
@require_permission("orders.create")
async def create_order(
    order_data: OrderCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session)
):
    """
    Crear un nuevo pedido.
    Requiere autenticación activa y permiso orders.create.
    """
    await validate_branch_access(order_data.branch_id, current_user, db)
    service = OrderService(db)
    return await service.create_order(order_data, current_user.company_id, current_user.id)

@router.get("/{order_id}", response_model=OrderRead)
@require_permission("orders.read")
async def get_order(
    order_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Obtiene los detalles de un pedido.
    """
    service = OrderService(session)
    return await service.get_order(order_id, current_user.company_id)


@router.patch("/{order_id}/status", response_model=OrderRead)
@require_permission("orders.update")
async def update_order_status(
    order_id: int,
    status_update: OrderUpdateStatus,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Actualiza el estado de un pedido siguiendo la máquina de estados.
    """
    service = OrderService(session)
    return await service.update_status(
        order_id=order_id,
        new_status=status_update.status,
        company_id=current_user.company_id,
        user=current_user
    )
