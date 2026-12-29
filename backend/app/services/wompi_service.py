"""
Integración de Pagos en Línea Wompi Colombia (Multi-Tenant).
Soporta:
1. Generación de firma criptográfica de integridad SHA-256 para Web Checkout / Link / Widget.
2. Recepción y verificación criptográfica de Webhooks (X-Event-Checksum / signature.checksum).
3. Configuración de credenciales Wompi por empresa (sandbox / producción) con enmascaramiento de secretos.
4. Simulación firmada en entorno sandbox para pruebas locales sin exponer túnel público.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, Optional
from urllib.parse import urlencode

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core.events import EVENT_ORDER_STATUS_CHANGED, event_bus
from app.models.company import Company
from app.models.order import Order, OrderStatus
from app.models.order_audit import OrderAudit
from app.models.payment import Payment, PaymentMethod, PaymentStatus
from app.services.crm_service import CrmService

logger = logging.getLogger(__name__)

DEMO_SANDBOX_PUBLIC_KEY = "pub_test_fastops_sandbox_demo"
DEMO_SANDBOX_INTEGRITY_SECRET = "test_integrity_fastops_sandbox_demo"
DEMO_SANDBOX_EVENTS_SECRET = "test_events_fastops_sandbox_demo"


def _mask_secret(secret: Optional[str]) -> Optional[str]:
    if not secret:
        return None
    if len(secret) <= 8:
        return "****"
    return f"{secret[:5]}****{secret[-4:]}"


def _extract_dot_path(obj: Dict[str, Any], dot_path: str) -> Any:
    current: Any = obj
    for part in dot_path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return ""
    return "" if current is None else current


class WompiService:
    def __init__(self, db: AsyncSession):
        self.db = db

    @staticmethod
    def compute_integrity_signature(
        reference: str,
        amount_in_cents: int,
        currency: str,
        integrity_secret: str,
        expiration_time: Optional[str] = None,
    ) -> str:
        """
        Fórmula oficial Wompi Colombia:
        SHA256(Referencia + MontoEnCentavos + Moneda + [ExpirationTime] + SecretoIntegridad)
        """
        if expiration_time:
            raw = f"{reference}{amount_in_cents}{currency}{expiration_time}{integrity_secret}"
        else:
            raw = f"{reference}{amount_in_cents}{currency}{integrity_secret}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def compute_webhook_checksum(
        data: Dict[str, Any],
        properties: list[str],
        timestamp: int | str,
        events_secret: str,
    ) -> str:
        """
        Fórmula oficial de eventos Wompi Colombia:
        SHA256(concat(valores de signature.properties en data) + timestamp + events_secret)
        """
        values = "".join(str(_extract_dot_path(data, prop)) for prop in properties)
        raw = f"{values}{timestamp}{events_secret}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @classmethod
    def verify_webhook_checksum(
        cls,
        payload: Dict[str, Any],
        events_secret: str,
        header_checksum: Optional[str] = None,
    ) -> bool:
        signature = payload.get("signature") or {}
        properties = signature.get("properties")
        timestamp = signature.get("timestamp")
        provided = header_checksum or signature.get("checksum")

        if not isinstance(properties, list) or timestamp is None or not provided or not events_secret:
            return False

        computed = cls.compute_webhook_checksum(
            data=payload.get("data") or {},
            properties=properties,
            timestamp=timestamp,
            events_secret=events_secret,
        )
        return hmac.compare_digest(computed.lower(), str(provided).strip().lower())

    def resolve_company_config(self, company: Company) -> Dict[str, Any]:
        raw = company.payment_config or {}
        env = raw.get("wompi_environment") or settings.WOMPI_ENVIRONMENT or "sandbox"
        pub_key = raw.get("wompi_public_key") or settings.WOMPI_PUBLIC_KEY or ""
        int_secret = raw.get("wompi_integrity_secret") or settings.WOMPI_INTEGRITY_SECRET or ""
        evt_secret = raw.get("wompi_events_secret") or settings.WOMPI_EVENTS_SECRET or ""
        redirect_url = raw.get("wompi_redirect_url") or settings.WOMPI_REDIRECT_URL or ""

        is_demo_sandbox = False
        if env == "sandbox" and (not pub_key or not int_secret):
            pub_key = pub_key or DEMO_SANDBOX_PUBLIC_KEY
            int_secret = int_secret or DEMO_SANDBOX_INTEGRITY_SECRET
            evt_secret = evt_secret or DEMO_SANDBOX_EVENTS_SECRET
            is_demo_sandbox = True

        return {
            "enabled": bool(raw.get("wompi_enabled", True)),
            "environment": env,
            "public_key": pub_key,
            "integrity_secret": int_secret,
            "events_secret": evt_secret,
            "redirect_url": redirect_url,
            "is_demo_sandbox": is_demo_sandbox,
        }

    def get_public_company_config(self, company: Company) -> Dict[str, Any]:
        raw = company.payment_config or {}
        resolved = self.resolve_company_config(company)
        return {
            "wompi_enabled": resolved["enabled"],
            "wompi_environment": resolved["environment"],
            "wompi_public_key": raw.get("wompi_public_key") or settings.WOMPI_PUBLIC_KEY or "",
            "has_integrity_secret": bool(raw.get("wompi_integrity_secret") or settings.WOMPI_INTEGRITY_SECRET),
            "integrity_secret_masked": _mask_secret(raw.get("wompi_integrity_secret")),
            "has_events_secret": bool(raw.get("wompi_events_secret") or settings.WOMPI_EVENTS_SECRET),
            "events_secret_masked": _mask_secret(raw.get("wompi_events_secret")),
            "wompi_redirect_url": resolved["redirect_url"],
            "is_demo_sandbox": resolved["is_demo_sandbox"],
            "webhook_path": "/payments/wompi/webhook",
        }

    async def update_company_config(
        self, company_id: int, updates: Dict[str, Any]
    ) -> Dict[str, Any]:
        company = await self.db.get(Company, company_id)
        if not company:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa no encontrada")

        current = dict(company.payment_config or {})
        if "wompi_enabled" in updates and updates["wompi_enabled"] is not None:
            current["wompi_enabled"] = bool(updates["wompi_enabled"])
        if updates.get("wompi_environment") in {"sandbox", "production"}:
            current["wompi_environment"] = updates["wompi_environment"]
        if "wompi_public_key" in updates and updates["wompi_public_key"] is not None:
            current["wompi_public_key"] = updates["wompi_public_key"].strip()
        if updates.get("wompi_integrity_secret"):
            current["wompi_integrity_secret"] = updates["wompi_integrity_secret"].strip()
        if updates.get("wompi_events_secret"):
            current["wompi_events_secret"] = updates["wompi_events_secret"].strip()
        if "wompi_redirect_url" in updates and updates["wompi_redirect_url"] is not None:
            current["wompi_redirect_url"] = updates["wompi_redirect_url"].strip()

        company.payment_config = current
        company.updated_at = datetime.utcnow()
        self.db.add(company)
        await self.db.commit()
        await self.db.refresh(company)
        return self.get_public_company_config(company)

    async def create_checkout_session(
        self,
        order_id: int,
        company_id: int,
        user_id: int,
        redirect_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        company = await self.db.get(Company, company_id)
        if not company:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa no encontrada")

        cfg = self.resolve_company_config(company)
        if not cfg["enabled"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Pagos con Wompi están deshabilitados para esta empresa",
            )
        if cfg["environment"] == "production" and (not cfg["public_key"] or not cfg["integrity_secret"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Configura tu Llave Pública y Secreto de Integridad Wompi antes de cobrar en producción",
            )

        stmt = (
            select(Order)
            .where(Order.id == order_id, Order.company_id == company_id)
            .options(selectinload(Order.payments))
        )
        order = (await self.db.execute(stmt)).scalar_one_or_none()
        if not order:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada")
        if order.status == OrderStatus.CANCELLED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se puede generar link de pago para una orden cancelada",
            )

        paid = sum(
            (Decimal(str(p.amount)) for p in order.payments if p.status == PaymentStatus.COMPLETED),
            Decimal("0.00"),
        )
        pending_amount = (Decimal(str(order.total)) - paid).quantize(Decimal("0.01"))
        if pending_amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Esta orden ya se encuentra pagada en su totalidad",
            )

        amount_in_cents = int((pending_amount * Decimal("100")).quantize(Decimal("1")))
        currency = "COP"

        # Reusar referencia pendiente del mismo monto si existe
        existing_pending = next(
            (
                p
                for p in order.payments
                if p.method == PaymentMethod.WOMPI
                and p.status == PaymentStatus.PENDING
                and Decimal(str(p.amount)).quantize(Decimal("0.01")) == pending_amount
                and p.transaction_id
            ),
            None,
        )

        if existing_pending:
            reference = existing_pending.transaction_id
            payment = existing_pending
        else:
            short_token = uuid.uuid4().hex[:8].upper()
            reference = f"WO-{company_id}-{order.id}-{short_token}"
            payment = Payment(
                company_id=company_id,
                branch_id=order.branch_id,
                user_id=user_id,
                order_id=order.id,
                amount=pending_amount,
                method=PaymentMethod.WOMPI,
                status=PaymentStatus.PENDING,
                transaction_id=reference,
            )
            self.db.add(payment)
            await self.db.commit()
            await self.db.refresh(payment)

        signature = self.compute_integrity_signature(
            reference=reference,
            amount_in_cents=amount_in_cents,
            currency=currency,
            integrity_secret=cfg["integrity_secret"],
        )

        final_redirect = redirect_url or cfg["redirect_url"]
        query_params = {
            "public-key": cfg["public_key"],
            "currency": currency,
            "amount-in-cents": str(amount_in_cents),
            "reference": reference,
            "signature:integrity": signature,
        }
        if final_redirect:
            query_params["redirect-url"] = final_redirect

        checkout_url = f"https://checkout.wompi.co/p/?{urlencode(query_params)}"

        return {
            "payment_id": payment.id,
            "order_id": order.id,
            "order_number": order.order_number,
            "reference": reference,
            "amount": float(pending_amount),
            "amount_in_cents": amount_in_cents,
            "currency": currency,
            "public_key": cfg["public_key"],
            "signature_integrity": signature,
            "checkout_url": checkout_url,
            "environment": cfg["environment"],
            "is_demo_sandbox": cfg["is_demo_sandbox"],
        }

    async def process_webhook_event(
        self, payload: Dict[str, Any], header_checksum: Optional[str] = None
    ) -> Dict[str, Any]:
        event_type = payload.get("event")
        tx = (payload.get("data") or {}).get("transaction") or {}
        reference = tx.get("reference")
        wompi_status = str(tx.get("status") or "").upper()

        if event_type != "transaction.updated" or not reference:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Evento Wompi inválido o sin referencia de transacción",
            )

        stmt = select(Payment).where(
            Payment.transaction_id == reference,
            Payment.method == PaymentMethod.WOMPI,
        )
        payment = (await self.db.execute(stmt)).scalar_one_or_none()
        if not payment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Transacción con referencia '{reference}' no encontrada",
            )

        company = await self.db.get(Company, payment.company_id)
        if not company:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa no encontrada")

        cfg = self.resolve_company_config(company)
        if not self.verify_webhook_checksum(payload, cfg["events_secret"], header_checksum):
            logger.warning(f"Firma de Webhook Wompi inválida para referencia {reference}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Firma criptográfica de evento Wompi inválida",
            )

        # Idempotencia si el pago ya fue procesado como COMPLETED
        if payment.status == PaymentStatus.COMPLETED and wompi_status == "APPROVED":
            return {"status": "already_processed", "reference": reference, "payment_status": "completed"}

        ord_stmt = (
            select(Order)
            .where(Order.id == payment.order_id, Order.company_id == payment.company_id)
            .options(selectinload(Order.payments))
        )
        order = (await self.db.execute(ord_stmt)).scalar_one_or_none()

        if wompi_status == "APPROVED":
            payment.status = PaymentStatus.COMPLETED
            payment.updated_at = datetime.utcnow()
            self.db.add(payment)

            if order:
                total_paid = sum(
                    (
                        Decimal(str(p.amount))
                        for p in order.payments
                        if p.status == PaymentStatus.COMPLETED or p.id == payment.id
                    ),
                    Decimal("0.00"),
                )
                if total_paid >= Decimal(str(order.total)) and order.status == OrderStatus.PENDING:
                    old_val = order.status.value
                    order.status = OrderStatus.CONFIRMED
                    order.updated_at = datetime.utcnow()
                    self.db.add(order)
                    self.db.add(
                        OrderAudit(
                            order_id=order.id,
                            old_status=old_val,
                            new_status=OrderStatus.CONFIRMED.value,
                            changed_by_user_id=payment.user_id,
                            meta={
                                "reason": "wompi_webhook_approved",
                                "reference": reference,
                                "wompi_tx_id": tx.get("id"),
                            },
                        )
                    )
                    if order.customer_id:
                        await CrmService(self.db).award_loyalty_points(
                            company_id=order.company_id,
                            customer_id=order.customer_id,
                            paid_total=Decimal(str(order.total)),
                            auto_commit=False,
                        )

            await self.db.commit()

            if order:
                try:
                    await event_bus.publish(
                        EVENT_ORDER_STATUS_CHANGED,
                        {
                            "order_id": order.id,
                            "order_number": order.order_number,
                            "status": order.status.value if hasattr(order.status, "value") else str(order.status),
                            "company_id": order.company_id,
                            "branch_id": order.branch_id,
                        },
                    )
                except Exception as exc:
                    logger.warning(f"No se pudo publicar evento realtime tras pago Wompi: {exc}")

            return {
                "status": "processed",
                "reference": reference,
                "payment_status": "completed",
                "order_status": order.status.value if order else None,
            }

        if wompi_status in {"DECLINED", "VOIDED", "ERROR"}:
            if payment.status != PaymentStatus.COMPLETED:
                payment.status = PaymentStatus.FAILED
                payment.updated_at = datetime.utcnow()
                self.db.add(payment)
                await self.db.commit()
            return {"status": "processed", "reference": reference, "payment_status": "failed"}

        return {"status": "ignored", "reference": reference, "wompi_status": wompi_status}

    async def simulate_sandbox_webhook(
        self,
        reference: str,
        company_id: int,
        wompi_status: str = "APPROVED",
    ) -> Dict[str, Any]:
        """Simula un evento firmado de Wompi en modo Sandbox para pruebas locales end-to-end."""
        company = await self.db.get(Company, company_id)
        if not company:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa no encontrada")

        cfg = self.resolve_company_config(company)
        if cfg["environment"] == "production" and settings.ENVIRONMENT == "production":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="La simulación de pagos solo está permitida en entorno Sandbox",
            )

        stmt = select(Payment).where(
            Payment.transaction_id == reference,
            Payment.company_id == company_id,
            Payment.method == PaymentMethod.WOMPI,
        )
        payment = (await self.db.execute(stmt)).scalar_one_or_none()
        if not payment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago Wompi no encontrado")

        amount_in_cents = int((Decimal(str(payment.amount)) * Decimal("100")).quantize(Decimal("1")))
        ts = int(time.time())
        tx_id = f"sim-{uuid.uuid4().hex[:10]}"
        data = {
            "transaction": {
                "id": tx_id,
                "reference": reference,
                "status": wompi_status.upper(),
                "amount_in_cents": amount_in_cents,
                "currency": "COP",
            }
        }
        props = ["transaction.id", "transaction.status", "transaction.amount_in_cents"]
        checksum = self.compute_webhook_checksum(data, props, ts, cfg["events_secret"])
        event_payload = {
            "event": "transaction.updated",
            "data": data,
            "environment": "test",
            "signature": {
                "properties": props,
                "checksum": checksum,
                "timestamp": ts,
            },
            "timestamp": ts,
        }
        return await self.process_webhook_event(event_payload, header_checksum=checksum)
