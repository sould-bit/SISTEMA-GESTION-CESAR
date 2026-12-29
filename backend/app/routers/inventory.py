from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel

from app.database import get_session
from app.models.user import User
from app.models.product import Product
from app.models.inventory import Inventory, InventoryTransaction
from app.auth_deps import get_current_user
from app.core.permissions import require_permission
from app.core.branch_access import validate_branch_access
from app.services.inventory_service import InventoryService

router = APIRouter(prefix="/inventory", tags=["inventory"])

# -----------------------------------------------
# Schemas (DTOs)
# -----------------------------------------------
class StockAdjustmentRequest(BaseModel):
    branch_id: int
    product_id: int
    quantity_delta: Decimal
    transaction_type: str # IN, OUT, ADJ, WASTE
    reason: Optional[str] = None
    reference_id: Optional[str] = None

class InventoryResponse(BaseModel):
    id: int
    branch_id: int
    product_id: int
    stock: Decimal
    min_stock: Decimal
    bin_location: Optional[str]
    product_name: str
    updated_at: datetime

# -----------------------------------------------
# Endpoints
# -----------------------------------------------

@router.get("/{branch_id}", response_model=List[InventoryResponse])
@require_permission("inventory.read")
async def list_branch_inventory(
    branch_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Listar inventario de una sucursal"""
    await validate_branch_access(branch_id, current_user, session)
    
    statement = (
        select(Inventory)
        .options(selectinload(Inventory.product))
        .where(Inventory.branch_id == branch_id)
    )
    result = await session.execute(statement)
    inventory_items = result.scalars().all()
    
    response = []
    for item in inventory_items:
        product_name = item.product.name if item.product else f"Producto (ID: {item.product_id})"
        
        response.append(InventoryResponse(
            id=item.id,
            branch_id=item.branch_id,
            product_id=item.product_id,
            stock=item.stock,
            min_stock=item.min_stock,
            bin_location=item.bin_location,
            product_name=product_name,
            updated_at=item.updated_at
        ))
    return response

@router.post("/adjust", response_model=dict)
@require_permission("inventory.adjust")
async def adjust_stock(
    adjustment: StockAdjustmentRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Realizar ajuste manual de stock"""
    await validate_branch_access(adjustment.branch_id, current_user, session)

    prod_res = await session.execute(
        select(Product).where(
            Product.id == adjustment.product_id,
            Product.company_id == current_user.company_id,
        )
    )
    if not prod_res.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Producto no encontrado")

    service = InventoryService(session)
    
    try:
        inventory = await service.update_stock(
            branch_id=adjustment.branch_id,
            product_id=adjustment.product_id,
            quantity_delta=adjustment.quantity_delta,
            transaction_type=adjustment.transaction_type,
            user_id=current_user.id,
            reference_id=adjustment.reference_id,
            reason=adjustment.reason
        )
        return {"status": "success", "new_stock": inventory.stock, "message": "Ajuste realizado"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/alerts/{branch_id}")
@require_permission("inventory.read")
async def get_low_stock(
    branch_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Obtener productos con stock bajo"""
    await validate_branch_access(branch_id, current_user, session)
    service = InventoryService(session)
    alerts = await service.get_low_stock_alerts(branch_id)
    return alerts
