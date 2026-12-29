import logging
from typing import Optional, Set
from datetime import datetime
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text, update, select
from decimal import Decimal

from app.models.order import Order, OrderStatus
from app.models.order_audit import OrderAudit
from app.models.user import User
from app.models.role import Role
from app.models.ingredient_inventory import IngredientInventory, IngredientTransaction
from app.models.inventory import Inventory, InventoryTransaction
from app.core.events import (
    event_bus,
    EVENT_ORDER_STATUS_CHANGED,
    EVENT_ORDER_CANCELLED,
)
from app.core.workflows import get_workflow

logger = logging.getLogger(__name__)

class OrderStateMachine:
    """
    Máquina de Estados Finita para Pedidos.
    Controla las transiciones permitidas y efectos secundarios.
    """

    # Definición Estricta del Grafo de Estados
    VALID_TRANSITIONS: dict[OrderStatus, Set[OrderStatus]] = {
        OrderStatus.PENDING: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
        OrderStatus.CONFIRMED: {OrderStatus.PREPARING, OrderStatus.CANCELLED},
        OrderStatus.PREPARING: {OrderStatus.READY, OrderStatus.CANCELLED},
        OrderStatus.READY: {OrderStatus.DELIVERED, OrderStatus.CANCELLED},
        OrderStatus.DELIVERED: set(),  # Estado terminal
        OrderStatus.CANCELLED: set(),  # Estado terminal (No reabrir)
    }

    # Definición de RBAC (Opción A: Seguridad Integrada)
    RBAC_RULES: dict[tuple[OrderStatus, OrderStatus], Set[str]] = {
        # Cancelar algo confirmado/en preparación/listo es delicado -> Solo Jefes
        (OrderStatus.CONFIRMED, OrderStatus.CANCELLED): {"manager", "admin"},
        (OrderStatus.PREPARING, OrderStatus.CANCELLED): {"manager", "admin"},
        (OrderStatus.READY, OrderStatus.CANCELLED): {"manager", "admin"},
        # Entregar es tarea de meseros, cajeros y repartidores (y jefes)
        (OrderStatus.READY, OrderStatus.DELIVERED): {"waiter", "server", "cashier", "delivery", "manager", "admin"},
        # Cancelación simple (Pending -> Cancelled)
        (OrderStatus.PENDING, OrderStatus.CANCELLED): {"waiter", "server", "cashier", "manager", "admin"},
    }

    LEGACY_ROLE_MAP: dict[str, str] = {
        "cajero": "cashier",
        "mesero": "server",
        "cocinero": "cook",
        "repartidor": "delivery",
        "domiciliario": "delivery",
        "gerente": "manager",
        "administrador": "admin",
    }

    def __init__(self, db: AsyncSession, business_type: str = "restaurant"):
        self.db = db
        self.workflow = get_workflow(business_type)
        self.VALID_TRANSITIONS = self.workflow.transitions
        self.RBAC_RULES = self.workflow.rbac_rules

    async def _get_user_role_code(self, user: User) -> str:
        """Resuelve el código de rol real (RBAC v3.3 o fallback legacy normalizado)."""
        if getattr(user, "role_id", None):
            # Evitar lazy load en SQLAlchemy Async si user_role no está cargado
            if "user_role" in user.__dict__ and user.__dict__["user_role"] is not None:
                return user.__dict__["user_role"].code.lower()
            res = await self.db.execute(select(Role.code).where(Role.id == user.role_id))
            code = res.scalar_one_or_none()
            if code:
                return code.lower()

        raw_role = getattr(user, "role", None)
        if raw_role and not isinstance(raw_role, str):
            return getattr(raw_role, "code", getattr(raw_role, "name", "guest")).lower()
        if isinstance(raw_role, str) and raw_role.strip():
            normalized = raw_role.strip().lower()
            return self.LEGACY_ROLE_MAP.get(normalized, normalized)
        return "guest"

    async def transition(
        self, 
        order: Order, 
        new_status: OrderStatus, 
        user: Optional[User] = None,
        meta: Optional[dict] = None
    ) -> bool:
        """
        Intenta realizar una transición de estado segura.
        
        Principios:
        1. Idempotencia: Si ya está en new_status, retorna True (sin cambios).
        2. Validación: Verifica si la transición es permitida por el grafo.
        3. Seguridad (RBAC): Verifica si el usuario tiene rol para esta acción.
        4. Bloqueo Optimista: Usa rowcount para asegurar atomicidad.
        5. Auditoría: Registra el cambio.
        
        Returns:
            bool: True si cambió, False si era idempotente.
        Raises:
            HTTPException 400: Transición inválida.
            HTTPException 403: No autorizado (RBAC).
            HTTPException 409: Conflicto de concurrencia.
        """
        old_status = order.status

        # 1. Idempotencia
        if old_status == new_status:
            logger.info(f"🔁 Transición idempotente para Orden {order.id}: {old_status} -> {new_status}")
            return False

        # 2. Validación de Grafo
        allowed = self.VALID_TRANSITIONS.get(old_status, set())
        if new_status not in allowed:
            error_msg = f"Transición inválida: de '{old_status}' a '{new_status}' no es permitida."
            logger.warning(f"🚫 {error_msg} (Orden {order.id})")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_msg
            )

        # 3. Seguridad (RBAC) - Opción A
        if user:
            required_roles = self.RBAC_RULES.get((old_status, new_status))
            if required_roles:
                role_name = await self._get_user_role_code(user)
                if role_name not in required_roles:
                    logger.warning(f"🔒 Acceso Denegado: Usuario '{user.username}' ({role_name}) intentó {old_status}->{new_status}")
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"No tiene permisos para cambiar el estado a {new_status}"
                    )

        # 4. Hooks Transaccionales (Hooks Pre-Commit)
        await self._run_transactional_hooks(order, new_status, user=user)

        try:
            # 5. Ejecución con Bloqueo Optimista
            stmt = (
                update(Order)
                .where(Order.id == order.id)
                .where(Order.status == old_status)
                .values(
                    status=new_status.value, 
                    updated_at=datetime.utcnow()
                )
            )
            
            result = await self.db.execute(stmt)
            
            if result.rowcount == 0:
                logger.warning(f"⚔️ Conflicto de Concurrencia en Orden {order.id}")
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="El estado del pedido ha cambiado concurrentemente."
                )

            # 6. Auditoría
            old_val = old_status.value if hasattr(old_status, "value") else old_status
            new_val = new_status.value if hasattr(new_status, "value") else new_status
            
            audit_entry = OrderAudit(
                order_id=order.id,
                old_status=old_val,
                new_status=new_val,
                changed_by_user_id=user.id if user else None,
                meta=meta
            )
            self.db.add(audit_entry)
            
            # Commit de la transacción
            await self.db.commit()
            
            # Actualizar objeto en memoria
            order.status = new_status
            
            logger.info(f"✅ Estado Orden {order.id}: {old_status} -> {new_status}")

            # 7. Hooks Post-Commit (notificaciones no críticas)
            await self._run_post_commit_hooks(order, new_status)
            
            return True

        except HTTPException:
            # Re-lanzar excepciones HTTP conocidas (400, 403, 409)
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"❌ Error crítico en transición de estado: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Error interno al actualizar estado del pedido"
            )

    async def _run_transactional_hooks(self, order: Order, new_status: OrderStatus, user: Optional[User] = None):
        """
        Ejecuta lógicas críticas que deben ocurrir DENTRO de la transacción DB.
        Ej: Restaurar inventario al cancelar pedido (idempotente).
        """
        if new_status == OrderStatus.CONFIRMED:
            pass
        elif new_status == OrderStatus.CANCELLED:
            from app.services.inventory_service import InventoryService

            ref_id = f"ORDER-{order.order_number}"
            inv_service = InventoryService(self.db)
            user_id = user.id if user else None

            # Idempotencia: verificar si ya se restauró stock para este pedido (insumos)
            stmt_ing_restored = select(IngredientTransaction.id).where(
                IngredientTransaction.transaction_type == "ORDER_CANCEL_RESTORE",
                IngredientTransaction.reference_id == ref_id,
            )
            if not (await self.db.execute(stmt_ing_restored)).first():
                stmt_ing_sales = (
                    select(IngredientTransaction, IngredientInventory.ingredient_id, IngredientInventory.branch_id)
                    .join(IngredientInventory, IngredientTransaction.inventory_id == IngredientInventory.id)
                    .where(
                        IngredientTransaction.transaction_type == "SALE",
                        IngredientTransaction.reference_id == ref_id,
                    )
                )
                ing_rows = (await self.db.execute(stmt_ing_sales)).all()
                for txn, ingredient_id, branch_id in ing_rows:
                    restore_qty = abs(Decimal(str(txn.quantity)))
                    if restore_qty > 0:
                        await inv_service.restore_stock_to_batches(
                            branch_id=branch_id,
                            ingredient_id=ingredient_id,
                            quantity=restore_qty,
                            user_id=user_id,
                            reason=f"Cancelación Pedido {order.order_number}",
                            transaction_type="ORDER_CANCEL_RESTORE",
                            reference_id=ref_id,
                            auto_commit=False,
                        )

            # Idempotencia: verificar si ya se restauró stock para este pedido (productos)
            stmt_prod_restored = select(InventoryTransaction.id).where(
                InventoryTransaction.transaction_type == "ORDER_CANCEL_RESTORE",
                InventoryTransaction.reference_id == ref_id,
            )
            if not (await self.db.execute(stmt_prod_restored)).first():
                stmt_prod_sales = (
                    select(InventoryTransaction, Inventory.product_id, Inventory.branch_id)
                    .join(Inventory, InventoryTransaction.inventory_id == Inventory.id)
                    .where(
                        InventoryTransaction.transaction_type == "SALE",
                        InventoryTransaction.reference_id == ref_id,
                    )
                )
                prod_rows = (await self.db.execute(stmt_prod_sales)).all()
                for txn, product_id, branch_id in prod_rows:
                    restore_qty = abs(Decimal(str(txn.quantity)))
                    if restore_qty > 0:
                        await inv_service.update_stock(
                            branch_id=branch_id,
                            product_id=product_id,
                            quantity_delta=restore_qty,
                            transaction_type="ORDER_CANCEL_RESTORE",
                            user_id=user_id,
                            reference_id=ref_id,
                            reason=f"Cancelación Pedido {order.order_number}",
                            auto_commit=False,
                        )

    async def _run_post_commit_hooks(self, order: Order, new_status: OrderStatus):
        """
        Publica eventos de dominio post-commit (notificaciones, KDS, extensiones verticales).
        """
        status_val = new_status.value if hasattr(new_status, "value") else str(new_status)
        payload = {
            "order_id": order.id,
            "order_number": order.order_number,
            "status": status_val,
            "company_id": order.company_id,
            "branch_id": order.branch_id,
        }
        await event_bus.publish(EVENT_ORDER_STATUS_CHANGED, payload)
        if new_status == OrderStatus.CANCELLED:
            await event_bus.publish(EVENT_ORDER_CANCELLED, payload)
