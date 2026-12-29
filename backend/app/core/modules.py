"""
Registro central de módulos y presets multi-vertical.
Permite activar/desactivar capacidades por empresa:
- food_express: Comida Rápida / POS + CRM (Sin Inventario — ej. Cholados, Heladerías, Food Trucks)
- restaurant: Restaurante Completo (Inventario FIFO + Recetas + Domicilios + CRM + Wompi)
- carwash: Lavadero de Carros
- generic: Comercio / Servicios General
"""

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ModuleDefinition(BaseModel):
    id: str
    name: str
    description: str
    category: Literal["core", "addon", "vertical"]
    vertical: Optional[str] = None
    dependencies: List[str] = Field(default_factory=list)


MODULE_DEFINITIONS: List[ModuleDefinition] = [
    ModuleDefinition(
        id="core",
        name="Núcleo Plataforma",
        description="Empresas, sucursales, usuarios, roles RBAC, clientes y catálogo ágil.",
        category="core",
    ),
    ModuleDefinition(
        id="pos",
        name="Punto de Venta y Órdenes",
        description="Toma rápida de pedidos (en sitio y para llevar), adiciones/toppings y tablero Kanban.",
        category="addon",
        dependencies=["core"],
    ),
    ModuleDefinition(
        id="cash",
        name="Caja y Arqueos",
        description="Apertura de turno, monitoreo de efectivo/tarjetas/transferencias/Wompi y cierre de caja.",
        category="addon",
        dependencies=["core", "pos"],
    ),
    ModuleDefinition(
        id="crm_loyalty",
        name="CRM, Promociones y Fidelización",
        description="Segmentación RFM de clientes, puntos de fidelidad, descuentos, cupones e insights de recurrencia.",
        category="addon",
        dependencies=["core", "pos"],
    ),
    ModuleDefinition(
        id="payments_wompi",
        name="Pagos en Línea (Wompi)",
        description="Links de pago, QR y Web Checkout Wompi con firma SHA-256 y confirmación automática por Webhook.",
        category="addon",
        dependencies=["core", "pos"],
    ),
    ModuleDefinition(
        id="inventory_bom",
        name="Inventario FIFO e Insumos",
        description="Control opcional de insumos por lotes FIFO, kardex, alertas de stock mínimo y descuento automático.",
        category="addon",
        dependencies=["core"],
    ),
    ModuleDefinition(
        id="restaurant_kitchen",
        name="Cocina, Recetas y Producción",
        description="Fórmulas/recetas por plato, explosión de insumos, comandas de cocina y sub-recetas.",
        category="vertical",
        vertical="restaurant",
        dependencies=["core", "inventory_bom", "pos"],
    ),
    ModuleDefinition(
        id="restaurant_delivery",
        name="Domicilios y Repartidores",
        description="Asignación de domiciliarios propios, tarifas de envío, tracking de entrega y turnos de reparto.",
        category="vertical",
        vertical="restaurant",
        dependencies=["core", "pos"],
    ),
    ModuleDefinition(
        id="restaurant_menu_engineering",
        name="Ingeniería de Menú (BCG)",
        description="Matriz de popularidad vs margen real de receta con sugerencias de calibración de costos.",
        category="vertical",
        vertical="restaurant",
        dependencies=["core", "restaurant_kitchen"],
    ),
    ModuleDefinition(
        id="carwash_vehicles",
        name="Vehículos y Tarifas",
        description="Registro de placas, tipo de vehículo y tarifas diferenciadas por tamaño.",
        category="vertical",
        vertical="carwash",
        dependencies=["core", "pos"],
    ),
    ModuleDefinition(
        id="carwash_bays",
        name="Bahías e Inspección Check-in",
        description="Asignación de bahías, lista de inspección de ingreso y flujo de lavado.",
        category="vertical",
        vertical="carwash",
        dependencies=["core", "carwash_vehicles"],
    ),
    ModuleDefinition(
        id="carwash_commissions",
        name="Comisiones por Operario",
        description="Cálculo de comisiones por servicio lavado para el personal operativo.",
        category="vertical",
        vertical="carwash",
        dependencies=["core", "pos", "carwash_vehicles"],
    ),
]

MODULES_BY_ID: Dict[str, ModuleDefinition] = {m.id: m for m in MODULE_DEFINITIONS}

VERTICAL_PRESETS: Dict[str, List[str]] = {
    "food_express": [
        "core",
        "pos",
        "cash",
        "crm_loyalty",
        "payments_wompi",
    ],
    "restaurant": [
        "core",
        "pos",
        "cash",
        "crm_loyalty",
        "payments_wompi",
        "inventory_bom",
        "restaurant_kitchen",
        "restaurant_delivery",
        "restaurant_menu_engineering",
    ],
    "carwash": [
        "core",
        "pos",
        "cash",
        "crm_loyalty",
        "payments_wompi",
        "inventory_bom",
        "carwash_vehicles",
        "carwash_bays",
        "carwash_commissions",
    ],
    "generic": [
        "core",
        "pos",
        "cash",
        "crm_loyalty",
        "payments_wompi",
    ],
}

VERTICAL_LABELS: Dict[str, str] = {
    "food_express": "Comida Rápida / POS + CRM (Sin Inventario)",
    "restaurant": "Restaurante Completo (Inventario + Recetas + Domicilios)",
    "carwash": "Lavadero de Carros",
    "generic": "Comercio / Servicios General",
}


class ModuleRegistry:
    """Utilidades para resolver y validar módulos activos por empresa."""

    @staticmethod
    def list_modules() -> List[ModuleDefinition]:
        return list(MODULE_DEFINITIONS)

    @staticmethod
    def list_verticals() -> List[dict]:
        return [
            {
                "id": vid,
                "name": VERTICAL_LABELS.get(vid, vid),
                "default_modules": mods,
            }
            for vid, mods in VERTICAL_PRESETS.items()
        ]

    @staticmethod
    def get_preset(business_type: str) -> List[str]:
        return list(VERTICAL_PRESETS.get(business_type, VERTICAL_PRESETS["restaurant"]))

    @classmethod
    def resolve_company_modules(cls, company) -> List[str]:
        """Devuelve la lista efectiva de módulos activos para una empresa."""
        business_type = getattr(company, "business_type", None) or "restaurant"
        explicit = getattr(company, "enabled_modules", None)
        if explicit is None:
            return cls.get_preset(business_type)
        return cls.validate_modules(explicit)

    @classmethod
    def is_module_enabled(cls, company, module_id: str) -> bool:
        return module_id in cls.resolve_company_modules(company)

    @classmethod
    def validate_modules(cls, module_ids: List[str]) -> List[str]:
        """
        Valida IDs de módulo, fuerza la inclusión de 'core' y resuelve dependencias transitivas.
        """
        unknown = [mid for mid in module_ids if mid not in MODULES_BY_ID]
        if unknown:
            raise ValueError(f"Módulos desconocidos: {', '.join(unknown)}")

        resolved = {"core"}
        stack = list(module_ids)
        while stack:
            mid = stack.pop()
            if mid not in resolved:
                resolved.add(mid)
                defn = MODULES_BY_ID[mid]
                for dep in defn.dependencies:
                    if dep not in resolved:
                        stack.append(dep)

        # Preservar el orden canónico definido en MODULE_DEFINITIONS
        return [m.id for m in MODULE_DEFINITIONS if m.id in resolved]
