"""
EventBus asíncrono en proceso para desacoplar el Core de módulos verticales y notificaciones.
"""

import inspect
import logging
from collections import defaultdict
from typing import Any, Callable, Dict, List

logger = logging.getLogger(__name__)

EVENT_ORDER_CREATED = "order.created"
EVENT_ORDER_STATUS_CHANGED = "order.status_changed"
EVENT_ORDER_CANCELLED = "order.cancelled"

EventHandler = Callable[[Dict[str, Any]], Any]


class EventBus:
    """Bus de eventos de dominio ligero con aislamiento de errores por handler."""

    def __init__(self) -> None:
        self._handlers: Dict[str, List[EventHandler]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: EventHandler) -> None:
        if handler not in self._handlers[event_name]:
            self._handlers[event_name].append(handler)

    def unsubscribe(self, event_name: str, handler: EventHandler) -> None:
        handlers = self._handlers.get(event_name, [])
        if handler in handlers:
            handlers.remove(handler)

    def clear(self) -> None:
        self._handlers.clear()

    async def publish(self, event_name: str, payload: Dict[str, Any]) -> None:
        handlers = list(self._handlers.get(event_name, []))
        for handler in handlers:
            try:
                result = handler(payload)
                if inspect.isawaitable(result):
                    await result
            except Exception as exc:
                logger.error(f"Error en handler '{handler}' para evento '{event_name}': {exc}")


event_bus = EventBus()
