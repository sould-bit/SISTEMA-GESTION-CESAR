"""
Registro de handlers por defecto del EventBus (idempotente).
"""

import logging
from typing import Any, Dict

from app.core.events import (
    event_bus,
    EVENT_ORDER_CREATED,
    EVENT_ORDER_STATUS_CHANGED,
)
from app.services.notification_service import NotificationService

logger = logging.getLogger(__name__)

_REGISTERED = False


async def _handle_order_created(payload: Dict[str, Any]) -> None:
    order = payload.get("order")
    company_id = payload.get("company_id")
    branch_id = payload.get("branch_id")
    business_type = payload.get("business_type", "restaurant")

    if order is None or company_id is None:
        return

    await NotificationService.notify_order_created(order, company_id)
    if business_type == "restaurant" and branch_id is not None:
        await NotificationService.notify_kitchen(order, branch_id)


async def _handle_order_status_changed(payload: Dict[str, Any]) -> None:
    order_id = payload.get("order_id")
    status = payload.get("status")
    company_id = payload.get("company_id")
    branch_id = payload.get("branch_id")

    if order_id is None or status is None or company_id is None or branch_id is None:
        return

    await NotificationService.notify_order_status(order_id, status, company_id, branch_id)


def register_default_event_handlers() -> None:
    """Registra los suscriptores estándar una sola vez."""
    global _REGISTERED
    if _REGISTERED:
        return
    event_bus.subscribe(EVENT_ORDER_CREATED, _handle_order_created)
    event_bus.subscribe(EVENT_ORDER_STATUS_CHANGED, _handle_order_status_changed)
    _REGISTERED = True
    logger.info("Handlers de eventos de dominio registrados")
