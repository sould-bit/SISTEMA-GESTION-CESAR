"""
Registro central de módulos y presets multi-vertical.
Permite activar/desactivar capacidades por empresa (restaurante, lavadero, genérico).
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
        description="Empresas, sucursales, usuarios, roles RBAC, clientes y catálogo base.",
        category="core",
    ),
    ModuleDefinition(
        id="pos",
        name="Punto de Venta y Órdenes",
        description="Creación y gestión de órdenes, ítems, modificadores/extras y estados.",
        category="addon",
        dependencies=["core"],
    ),
    ModuleDefinition(
        id="cash",
        name="Caja y Arqueos",
        description="Apertura, seguimiento de totales por método de pago y cierre de caja.",
        category="addon",
        dependencies=["core", "pos"],
    ),
    ModuleDefinition(
        id="inventory_bom",
        name="Inventario FIFO e Insumos",
        description="Control de insumos por lotes FIFO, kardex, ajustes y consumo por fórmula.",
        category="addon",
        dependencies=["core"],
    ),
    ModuleDefinition(
        id="restaurant_kitchen",
        name="Cocina y Producción Interna",
        description="Recetas, comandas de cocina y transformación de insumos en cocina.",
        category="vertical",
        vertical="restaurant",
        dependencies=["core", "inventory_bom", "pos"],
    ),
    ModuleDefinition(
        id="restaurant_delivery",
        name="Domicilios y Repartidores",
        description="Asignación de domiciliarios, tracking de entrega y turnos de reparto.",
        category="vertical",
        vertical="restaurant",
        dependencies=["core", "pos"],
    ),
    ModuleDefinition(
        id="restaurant_menu_engineering",
        name="Ingeniería de Menú (BCG)",
        description="Análisis de popularidad y margen con sugerencias de calibración de recetas.",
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
    "restaurant": [
        "core",
        "pos",
        "cash",
        "inventory_bom",
        "restaurant_kitchen",
        "restaurant_delivery",
        "restaurant_menu_engineering",
    ],
    "carwash": [
        "core",
        "pos",
        "cash",
        "inventory_bom",
        "carwash_vehicles",
        "carwash_bays",
        "carwash_commissions",
    ],
    "generic": [
        "core",
        "pos",
        "cash",
        "inventory_bom",
    ],
}

VERTICAL_LABELS: Dict[str, str] = {
    "restaurant": "Restaurante / Gastronomía",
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
