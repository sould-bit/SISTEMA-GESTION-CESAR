"""
Router para Ingredientes (Insumos / Materia Prima).

Endpoints CRUD para gestionar ingredientes que se usan en recetas.
"""

from typing import List, Optional
import uuid
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.auth_deps import get_current_user
from app.core.permissions import require_permission
from app.core.branch_access import resolve_user_branch_id
from app.models.user import User
from app.services.ingredient_service import IngredientService
from app.services.cost_engine_service import CostEngineService
from app.services.inventory_service import InventoryService
from app.models.ingredient_inventory import IngredientInventory
from app.schemas.ingredients import (
    IngredientCreate,
    IngredientUpdate,
    IngredientResponse,
    IngredientListResponse,
    IngredientCostUpdate,
    IngredientStockUpdate,
    IngredientCostHistoryResponse,
    IngredientStockMovementResponse,
    IngredientBatchResponse,
    IngredientBatchUpdate,
    IngredientInventorySettingsUpdate,
    TransactionRevert,
)

router = APIRouter(
    prefix="/ingredients",
    tags=["Ingredients"],
    responses={404: {"description": "Not found"}},
)




@router.get("/", response_model=List[IngredientListResponse])
@require_permission("inventory.read")
async def list_ingredients(
    active_only: bool = Query(True, description="Solo ingredientes activos"),
    ingredient_type: str = Query(None, description="Filtrar por tipo (RAW, PROCESSED, MERCHANDISE)"),
    search: str = Query(None, description="Buscar por nombre o SKU"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Lista ingredientes de la empresa del usuario."""
    service = IngredientService(session)
    ingredients = await service.list_by_company(
        company_id=current_user.company_id,
        active_only=active_only,
        skip=skip,
        limit=limit,
        branch_id=current_user.branch_id,
        ingredient_type=ingredient_type,
        search=search,
    )
    return ingredients


@router.get("/audits/history", response_model=List[IngredientStockMovementResponse])
@require_permission("inventory.read")
async def get_global_audit_history(
    limit: int = Query(100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Obtiene el historial global de auditorías (movimientos de ajuste)."""
    inv_service = InventoryService(session)
    history = await inv_service.get_global_audit_history(
        company_id=current_user.company_id,
        limit=limit
    )
    return history


@router.post("/transactions/{transaction_id}/revert", response_model=dict)
@require_permission("inventory.adjust")
async def revert_transaction(
    transaction_id: uuid.UUID,
    data: TransactionRevert,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Revierte un movimiento de inventario."""
    inv_service = InventoryService(session)
    inventory, transaction = await inv_service.revert_ingredient_transaction(
        transaction_id=transaction_id, 
        user_id=current_user.id,
        company_id=current_user.company_id,
        reason=data.reason
    )
    
    return {
        "status": "success",
        "new_stock": inventory.stock,
        "ingredient_id": inventory.ingredient_id,
        "reason_recorded": transaction.reason
    }


@router.get("/{ingredient_id}", response_model=IngredientResponse)
@require_permission("inventory.read")
async def get_ingredient(
    ingredient_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Obtiene un ingrediente por ID."""
    service = IngredientService(session)
    ingredient = await service.get_by_id(ingredient_id)
    
    if not ingredient:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    
    if ingredient.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    return ingredient


@router.post("/", response_model=IngredientResponse, status_code=201)
@require_permission("inventory.adjust")
async def create_ingredient(
    data: IngredientCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Crea un nuevo ingrediente."""
    service = IngredientService(session)
    ingredient = await service.create(
        company_id=current_user.company_id,
        name=data.name,
        sku=data.sku,
        base_unit=data.base_unit,
        current_cost=data.current_cost,
        yield_factor=data.yield_factor,
        category_id=data.category_id,
        ingredient_type=data.ingredient_type,  # Pass the type from request
    )
    return ingredient


@router.patch("/{ingredient_id}", response_model=IngredientResponse)
@require_permission("inventory.adjust")
async def update_ingredient(
    ingredient_id: uuid.UUID,
    data: IngredientUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Actualiza un ingrediente existente."""
    service = IngredientService(session)
    
    # Verificar propiedad
    existing = await service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    ingredient = await service.update(
        ingredient_id=ingredient_id,
        name=data.name,
        sku=data.sku,
        base_unit=data.base_unit,
        current_cost=data.current_cost,
        yield_factor=data.yield_factor,
        category_id=data.category_id,
        is_active=data.is_active,
    )
    return ingredient


@router.delete("/{ingredient_id}", status_code=204)
@require_permission("inventory.adjust")
async def delete_ingredient(
    ingredient_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Elimina lógicamente un ingrediente (soft delete)."""
    service = IngredientService(session)
    
    existing = await service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    await service.delete(ingredient_id)
    return None


@router.post("/{ingredient_id}/update-cost", response_model=IngredientResponse)
@require_permission("inventory.adjust")
async def update_ingredient_cost(
    ingredient_id: uuid.UUID,
    data: IngredientCostUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Actualiza el costo de un ingrediente y recalcula las recetas afectadas.
    
    Típicamente usado después de registrar una compra.
    """
    service = IngredientService(session)
    
    existing = await service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    ingredient = await service.update_cost_from_purchase(
        ingredient_id=ingredient_id,
        new_cost=data.new_cost,
        use_weighted_average=data.use_weighted_average,
        user_id=current_user.id,
        reason=data.reason,
    )
    
    # Recalcular recetas afectadas
    cost_engine = CostEngineService(session)
    await cost_engine.recalculate_all_recipes_for_ingredient(ingredient_id)
    
    return ingredient

@router.get("/{ingredient_id}/cost-history", response_model=List[IngredientCostHistoryResponse])
@require_permission("inventory.read")
async def get_cost_history(
    ingredient_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Obtiene el historial de costos de un ingrediente."""
    service = IngredientService(session)
    
    existing = await service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
        
    history = await service.get_cost_history(ingredient_id)
    return history


@router.get("/{ingredient_id}/history", response_model=List[IngredientStockMovementResponse])
@require_permission("inventory.read")
async def get_ingredient_history(
    ingredient_id: uuid.UUID,
    limit: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Obtiene el historial de movimientos de stock de un ingrediente."""
    # Verificar propiedad del ingrediente
    ing_service = IngredientService(session)
    existing = await ing_service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
        
    inv_service = InventoryService(session)
    history = await inv_service.get_ingredient_history(ingredient_id, limit=limit)
    return history


@router.get("/{ingredient_id}/batches", response_model=List[IngredientBatchResponse])
@require_permission("inventory.read")
async def get_ingredient_batches(
    ingredient_id: uuid.UUID,
    active_only: bool = Query(True),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Obtiene los lotes (batches) de un ingrediente."""
    service = IngredientService(session)
    
    existing = await service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
        
    batches = await service.get_batches(ingredient_id, active_only=active_only)
    return batches


@router.get("/{ingredient_id}/impact", response_model=dict)
@require_permission("inventory.read")
async def get_ingredient_impact(
    ingredient_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Analiza el impacto de un ingrediente en el menú.
    
    Retorna el número de recetas que lo usan, costo total y uso promedio.
    """
    service = IngredientService(session)
    
    existing = await service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    cost_engine = CostEngineService(session)
    impact = await cost_engine.get_ingredient_impact_analysis(ingredient_id)
    
    return impact


@router.post("/{ingredient_id}/stock", response_model=dict)
@require_permission("inventory.adjust")
async def update_ingredient_stock(
    ingredient_id: uuid.UUID,
    data: IngredientStockUpdate,
    branch_id: Optional[int] = Query(None, description="ID de sucursal"),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Actualiza el stock físico de un ingrediente.
    
    Usado para:
    - Registrar inventario inicial
    - Entrada de compras (si se maneja cantidad)
    - Ajustes por merma/pérdida
    """
    # Verificar propiedad del ingrediente
    ing_service = IngredientService(session)
    existing = await ing_service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Preparar cantidad (si es OUT, debe ser negativa)
    quantity = data.quantity
    if data.transaction_type == "OUT":
        quantity = quantity * -1
        
    # Usar InventoryService para actualizar el stock
    inv_service = InventoryService(session)
    
    resolved_branch_id = await resolve_user_branch_id(session, current_user, branch_id)
    
    inventory, _, _, _ = await inv_service.update_ingredient_stock(
        branch_id=resolved_branch_id,
        ingredient_id=ingredient_id,
        quantity_delta=quantity,
        transaction_type=data.transaction_type,
        user_id=current_user.id,
        reference_id=data.reference_id,
        reason=data.reason,
        cost_per_unit=data.cost_per_unit,
        supplier=data.supplier
    )
    
    return {
        "ingredient_id": ingredient_id,
        "new_stock": inventory.stock,
        "branch_id": resolved_branch_id
    }


@router.patch("/batches/{batch_id}", response_model=IngredientBatchResponse)
@require_permission("inventory.adjust")
async def update_batch(
    batch_id: uuid.UUID,
    data: IngredientBatchUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Actualiza un lote específico.
    
    Permite modificar cantidad restante, proveedor o desactivar el lote.
    """
    service = IngredientService(session)
    
    # Obtener el batch y verificar propiedad
    batch = await service.get_batch_by_id(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    
    ingredient = await service.get_by_id(batch.ingredient_id)
    if not ingredient or ingredient.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Actualizar el batch
    updated_batch = await service.update_batch(
        batch_id=batch_id,
        quantity_initial=data.quantity_initial,
        quantity_remaining=data.quantity_remaining,
        cost_per_unit=data.cost_per_unit,
        total_cost=data.total_cost,
        supplier=data.supplier,
        is_active=data.is_active
    )
    
    return updated_batch


@router.delete("/batches/{batch_id}", status_code=204)
@require_permission("inventory.adjust")
async def delete_batch(
    batch_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Elimina un lote específico.
    
    Este es un hard delete. Se recomienda usar PATCH para desactivar.
    """
    service = IngredientService(session)
    
    # Obtener el batch y verificar propiedad
    batch = await service.get_batch_by_id(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    
    ingredient = await service.get_by_id(batch.ingredient_id)
    if not ingredient or ingredient.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Intentar revertir producción si aplica
    # Si el lote fue producido internamente, revert_production_by_output_batch 
    # maneja todo: restaurar inputs, restar output, eliminar batch y evento
    from app.services.production_service import ProductionService
    prod_service = ProductionService(session)
    was_production = await prod_service.revert_production_by_output_batch(batch_id)
    
    if not was_production:
        # Solo eliminar si NO era de producción (compra/ajuste)
        await service.delete_batch(batch_id)
    
    
    return None


@router.patch("/{ingredient_id}/inventory", response_model=dict)
@require_permission("inventory.adjust")
async def update_ingredient_inventory_settings(
    ingredient_id: uuid.UUID,
    data: IngredientInventorySettingsUpdate,
    branch_id: Optional[int] = Query(None, description="ID de sucursal"),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Actualiza configuraciones de inventario (min/max stock) para la sucursal actual.
    """
    # Verificar propiedad del ingrediente
    ing_service = IngredientService(session)
    existing = await ing_service.get_by_id(ingredient_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    if existing.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    resolved_branch_id = await resolve_user_branch_id(session, current_user, branch_id)
    
    # Buscar el registro de inventario
    from sqlalchemy import select
    from app.models.ingredient_inventory import IngredientInventory
    
    stmt = select(IngredientInventory).where(
        IngredientInventory.branch_id == resolved_branch_id,
        IngredientInventory.ingredient_id == ingredient_id
    )
    result = await session.execute(stmt)
    inventory = result.scalar_one_or_none()
    
    if not inventory:
        # Inicializar si no existe
        inventory = IngredientInventory(
            branch_id=resolved_branch_id,
            ingredient_id=ingredient_id,
            stock=Decimal(0),
            min_stock=Decimal(0)
        )
        session.add(inventory)
    
    # Actualizar campos
    if data.min_stock is not None:
        inventory.min_stock = data.min_stock
    if data.max_stock is not None:
        inventory.max_stock = data.max_stock
        
    session.add(inventory)
    await session.commit()
    await session.refresh(inventory)
    
    return {
        "ingredient_id": ingredient_id,
        "branch_id": resolved_branch_id,
        "min_stock": inventory.min_stock,
        "max_stock": inventory.max_stock
    }
