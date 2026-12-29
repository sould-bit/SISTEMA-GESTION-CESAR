"""
Definiciones de flujo de estados (Workflow) configurables por vertical de negocio.
Desacopla las reglas de transición y etiquetas del dominio restaurante.
"""

from dataclasses import dataclass
from typing import Dict, Set, Tuple
from app.models.order import OrderStatus


@dataclass(frozen=True)
class WorkflowDefinition:
    business_type: str
    transitions: Dict[OrderStatus, Set[OrderStatus]]
    rbac_rules: Dict[Tuple[OrderStatus, OrderStatus], Set[str]]
    status_labels: Dict[str, str]

    def to_dict(self) -> dict:
        return {
            "business_type": self.business_type,
            "status_labels": self.status_labels,
            "transitions": {
                k.value: sorted(v.value for v in vals)
                for k, vals in self.transitions.items()
            },
        }


_STANDARD_TRANSITIONS: Dict[OrderStatus, Set[OrderStatus]] = {
    OrderStatus.PENDING: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PREPARING, OrderStatus.CANCELLED},
    OrderStatus.PREPARING: {OrderStatus.READY, OrderStatus.CANCELLED},
    OrderStatus.READY: {OrderStatus.DELIVERED, OrderStatus.CANCELLED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}

_STANDARD_RBAC_RULES: Dict[Tuple[OrderStatus, OrderStatus], Set[str]] = {
    (OrderStatus.CONFIRMED, OrderStatus.CANCELLED): {"manager", "admin"},
    (OrderStatus.PREPARING, OrderStatus.CANCELLED): {"manager", "admin"},
    (OrderStatus.READY, OrderStatus.CANCELLED): {"manager", "admin"},
    (OrderStatus.READY, OrderStatus.DELIVERED): {"waiter", "server", "cashier", "delivery", "manager", "admin"},
    (OrderStatus.PENDING, OrderStatus.CANCELLED): {"waiter", "server", "cashier", "manager", "admin"},
}

WORKFLOW_PRESETS: Dict[str, WorkflowDefinition] = {
    "food_express": WorkflowDefinition(
        business_type="food_express",
        transitions=_STANDARD_TRANSITIONS,
        rbac_rules=_STANDARD_RBAC_RULES,
        status_labels={
            "pending": "Pendiente",
            "confirmed": "Pagado / Confirmado",
            "preparing": "Preparando",
            "ready": "Listo para Entregar",
            "delivered": "Entregado",
            "cancelled": "Cancelado",
        },
    ),
    "restaurant": WorkflowDefinition(
        business_type="restaurant",
        transitions=_STANDARD_TRANSITIONS,
        rbac_rules=_STANDARD_RBAC_RULES,
        status_labels={
            "pending": "Pendiente",
            "confirmed": "Confirmado",
            "preparing": "En Preparación",
            "ready": "Listo",
            "delivered": "Entregado",
            "cancelled": "Cancelado",
        },
    ),
    "carwash": WorkflowDefinition(
        business_type="carwash",
        transitions=_STANDARD_TRANSITIONS,
        rbac_rules=_STANDARD_RBAC_RULES,
        status_labels={
            "pending": "Recepción",
            "confirmed": "En Espera",
            "preparing": "En Lavado / Bahía",
            "ready": "Control Calidad / Listo",
            "delivered": "Entregado",
            "cancelled": "Cancelado",
        },
    ),
    "generic": WorkflowDefinition(
        business_type="generic",
        transitions=_STANDARD_TRANSITIONS,
        rbac_rules=_STANDARD_RBAC_RULES,
        status_labels={
            "pending": "Pendiente",
            "confirmed": "Confirmado",
            "preparing": "En Proceso",
            "ready": "Listo",
            "delivered": "Entregado",
            "cancelled": "Cancelado",
        },
    ),
}


def get_workflow(business_type: str = "restaurant") -> WorkflowDefinition:
    """Retorna la definición de flujo para el vertical solicitado."""
    return WORKFLOW_PRESETS.get(business_type, WORKFLOW_PRESETS["restaurant"])
