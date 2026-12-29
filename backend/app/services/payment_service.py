
import logging
from typing import List, Optional
from uuid import UUID
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from fastapi import HTTPException, status
from sqlalchemy.orm import selectinload

from app.models.payment import Payment, PaymentMethod, PaymentStatus
from app.models.order import Order, OrderStatus
from app.models.order_audit import OrderAudit
from app.models.audit_log import AuditAction
from app.schemas.payment import PaymentCreate
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)

class PaymentService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def process_payment(self, payment_data: PaymentCreate, user_id: int, company_id: int) -> Payment:
        """
        Registra un nuevo pago para una orden.
        Valida que la orden exista y pertenezca a la empresa.
        Actualiza el estado de la orden si se completa el pago.
        """
        try:
            # 1. Validar Orden (con bloqueo pesimista en PostgreSQL)
            stmt = select(Order).where(
                Order.id == payment_data.order_id,
                Order.company_id == company_id
            ).options(selectinload(Order.payments))

            if self.db.bind and self.db.bind.dialect.name != "sqlite":
                stmt = stmt.with_for_update()
            
            result = await self.db.execute(stmt)
            order = result.scalar_one_or_none()

            if not order:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Orden no encontrada o no pertenece a su empresa"
                )

            if order.status == OrderStatus.CANCELLED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No se pueden registrar pagos a una orden cancelada"
                )

            # 2. Validar Montos (Opcional - Evitar sobrepago masivo)
            total_paid = sum(p.amount for p in order.payments if p.status == PaymentStatus.COMPLETED)
            remaining = order.total - total_paid
            
            if payment_data.amount <= 0:
                 raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El monto del pago debe ser mayor a 0"
                )
            
            # (Opcional) Permitir propinas o deshabilitar sobrepago estricto
            # if payment_data.amount > remaining:
            #     # Podríamos aceptar y registrar como "CAMBIO" o rechazar
            #     pass

            # 3. Crear Pago
            new_payment = Payment(
                company_id=company_id,
                branch_id=order.branch_id,
                user_id=user_id,
                order_id=order.id,
                amount=payment_data.amount,
                method=payment_data.method,
                status=PaymentStatus.COMPLETED, # Asumimos OK si llega aquí por ahora
                transaction_id=payment_data.transaction_id,
                created_at=datetime.utcnow()
            )
            
            self.db.add(new_payment)
            
            # 4. Actualizar Estado de la Orden con auditoría atómica
            new_total_paid = total_paid + payment_data.amount
            
            if new_total_paid >= order.total and order.status == OrderStatus.PENDING:
                order.status = OrderStatus.CONFIRMED
                order.updated_at = datetime.utcnow()
                self.db.add(OrderAudit(
                    order_id=order.id,
                    old_status=OrderStatus.PENDING.value,
                    new_status=OrderStatus.CONFIRMED.value,
                    changed_by_user_id=user_id,
                    meta={"reason": "payment_completed", "payment_method": str(payment_data.method)},
                ))
                if order.customer_id:
                    from app.services.crm_service import CrmService
                    await CrmService(self.db).award_loyalty_points(
                        company_id=company_id,
                        customer_id=order.customer_id,
                        paid_total=Decimal(str(order.total)),
                        auto_commit=False,
                    )
                logger.info(f"✅ Orden {order.order_number} pagada totalmente. Estado -> CONFIRMED")
            
            await self.db.commit()
            await self.db.refresh(new_payment)
            
            return new_payment

        except HTTPException:
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"❌ Error procesando pago: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Error interno procesando el pago"
            )

    async def refund_payment(
        self,
        payment_id: int,
        company_id: int,
        user_id: int,
        username: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> Payment:
        """Marca un pago completado como reembolsado y registra auditoría."""
        stmt = select(Payment).where(
            Payment.id == payment_id,
            Payment.company_id == company_id,
        )
        result = await self.db.execute(stmt)
        payment = result.scalar_one_or_none()
        if not payment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Pago no encontrado",
            )

        if payment.status != PaymentStatus.COMPLETED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Solo se pueden reembolsar pagos completados (estado actual: {payment.status})",
            )

        payment.status = PaymentStatus.REFUNDED
        payment.updated_at = datetime.utcnow()
        self.db.add(payment)

        audit_service = AuditService(self.db)
        await audit_service.log_simple(
            action=AuditAction.ORDER_REFUND,
            company_id=company_id,
            user_id=user_id,
            username=username,
            entity_type="payment",
            entity_id=payment.id,
            description=reason or f"Reembolso de pago #{payment.id}",
        )

        await self.db.commit()
        await self.db.refresh(payment)
        return payment

    async def get_order_payments(self, order_id: int, company_id: int) -> List[Payment]:
        """
        Obtiene el historial de pagos de una orden.
        """
        stmt = select(Payment).where(
            Payment.order_id == order_id,
            Payment.company_id == company_id
        ).order_by(Payment.created_at.desc())
        
        result = await self.db.execute(stmt)
        return result.scalars().all()
