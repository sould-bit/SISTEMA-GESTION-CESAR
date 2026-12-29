#!/usr/bin/env python3
"""
Master Seed Script - Poblado integral e idempotente de datos de prueba
======================================================================

Fuente única de verdad RBAC: `RBACSyncService` + `app.core.rbac_defaults`.
Carga datos realistas en COP para múltiples perfiles operativos SaaS:
  - Cholados El Parque (`slug: cholados`, `business_type: food_express` — SIN inventario, con CRM y Wompi)
  - Restaurante FastOps (`slug: fastops`, `business_type: restaurant` — CON inventario FIFO, recetas y domicilios)
  - AutoSpa Express (`slug: autospa`, `business_type: carwash` — Lavadero multi-vertical)

Uso:
    python scripts/seed/master_seed.py
    python scripts/seed/master_seed.py --dry-run
    python scripts/seed/master_seed.py --company fastops
    python scripts/seed/master_seed.py --reset
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

# Agregar backend/ al path de importación
BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

DATA_DIR = BACKEND_ROOT / "data" / "seeds"

UNIT_CONVERSIONS: List[Dict[str, Any]] = [
    # Masa
    {"from_unit": "kg", "to_unit": "g", "factor": 1000.0},
    {"from_unit": "g", "to_unit": "kg", "factor": 0.001},
    {"from_unit": "lb", "to_unit": "g", "factor": 453.592},
    {"from_unit": "g", "to_unit": "lb", "factor": 0.00220462},
    {"from_unit": "lb", "to_unit": "kg", "factor": 0.453592},
    {"from_unit": "kg", "to_unit": "lb", "factor": 2.20462},
    {"from_unit": "oz", "to_unit": "g", "factor": 28.3495},
    {"from_unit": "g", "to_unit": "oz", "factor": 0.035274},
    # Volumen
    {"from_unit": "lt", "to_unit": "ml", "factor": 1000.0},
    {"from_unit": "ml", "to_unit": "lt", "factor": 0.001},
    {"from_unit": "gal", "to_unit": "lt", "factor": 3.78541},
    {"from_unit": "lt", "to_unit": "gal", "factor": 0.264172},
    # Unidades
    {"from_unit": "und", "to_unit": "und", "factor": 1.0},
]

# Tablas ordenadas de hijas -> padres para --reset seguro
RESET_TABLES_ORDER: List[str] = [
    "order_item_modifiers",
    "order_items",
    "payments",
    "order_audits",
    "print_jobs",
    "orders",
    "promotions",
    "order_counters",
    "cash_closures",
    "delivery_shifts",
    "customer_addresses",
    "customers",
    "modifier_recipe_items",
    "product_modifiers",
    "recipe_items",
    "production_event_input_batches",
    "production_event_inputs",
    "production_events",
    "inventory_count_items",
    "inventory_counts",
    "ingredient_transactions",
    "ingredient_batches",
    "ingredient_cost_history",
    "ingredient_inventory",
    "inventory_transactions",
    "inventory",
    "products",
    "recipes",
    "ingredients",
    "categories",
    "audit_logs",
    "users",
    "role_permissions",
    "roles",
    "permissions",
    "permission_categories",
    "branches",
    "subscriptions",
    "companies",
    "unit_conversions",
]

# Insumos base por empresa (incluye 2 bajos de stock en fastops y 1 en autospa)
INGREDIENTS_SEED: Dict[str, List[Dict[str, Any]]] = {
    "fastops": [
        {
            "sku": "INS-PAPA-KG",
            "name": "Papa Criolla / Francesa",
            "base_unit": "kg",
            "cost": Decimal("7200.00"),
            "yield_factor": 0.92,
            "stock_main": Decimal("25.000"),
            "min_stock_main": Decimal("8.000"),
            "stock_norte": Decimal("15.000"),
            "min_stock_norte": Decimal("6.000"),
            "supplier": "Fruver Central",
        },
        {
            "sku": "INS-SALCH-KG",
            "name": "Salchicha Ranchera",
            "base_unit": "kg",
            "cost": Decimal("22000.00"),
            "yield_factor": 0.98,
            "stock_main": Decimal("14.000"),
            "min_stock_main": Decimal("5.000"),
            "stock_norte": Decimal("10.000"),
            "min_stock_norte": Decimal("4.000"),
            "supplier": "Carnes del Valle",
        },
        {
            "sku": "INS-CARNE-KG",
            "name": "Carne Res Molida",
            "base_unit": "kg",
            "cost": Decimal("28500.00"),
            "yield_factor": 0.90,
            "stock_main": Decimal("18.000"),
            "min_stock_main": Decimal("6.000"),
            "stock_norte": Decimal("12.000"),
            "min_stock_norte": Decimal("5.000"),
            "supplier": "Frigorífico La Sabana",
        },
        {
            "sku": "INS-PAN-UND",
            "name": "Pan Brioche",
            "base_unit": "und",
            "cost": Decimal("1100.00"),
            "yield_factor": 1.0,
            "stock_main": Decimal("120.000"),
            "min_stock_main": Decimal("30.000"),
            "stock_norte": Decimal("80.000"),
            "min_stock_norte": Decimal("25.000"),
            "supplier": "Panadería Artesanal",
        },
        {
            "sku": "INS-QUESO-KG",
            "name": "Queso Cheddar",
            "base_unit": "kg",
            "cost": Decimal("34000.00"),
            "yield_factor": 0.97,
            "stock_main": Decimal("1.200"),
            "min_stock_main": Decimal("2.500"),  # Alerta stock bajo
            "stock_norte": Decimal("4.500"),
            "min_stock_norte": Decimal("2.000"),
            "supplier": "Lácteos Premium",
        },
        {
            "sku": "INS-TOC-KG",
            "name": "Tocineta Ahumada",
            "base_unit": "kg",
            "cost": Decimal("38000.00"),
            "yield_factor": 0.85,
            "stock_main": Decimal("0.800"),
            "min_stock_main": Decimal("2.000"),  # Alerta stock bajo
            "stock_norte": Decimal("3.200"),
            "min_stock_norte": Decimal("1.500"),
            "supplier": "Carnes del Valle",
        },
        {
            "sku": "INS-COST-KG",
            "name": "Costilla de Cerdo",
            "base_unit": "kg",
            "cost": Decimal("26000.00"),
            "yield_factor": 0.88,
            "stock_main": Decimal("16.000"),
            "min_stock_main": Decimal("5.000"),
            "stock_norte": Decimal("10.000"),
            "min_stock_norte": Decimal("4.000"),
            "supplier": "Porcicultura Andina",
        },
        {
            "sku": "INS-BBQ-LT",
            "name": "Salsa BBQ",
            "base_unit": "lt",
            "cost": Decimal("14500.00"),
            "yield_factor": 0.98,
            "stock_main": Decimal("8.000"),
            "min_stock_main": Decimal("2.500"),
            "stock_norte": Decimal("5.000"),
            "min_stock_norte": Decimal("2.000"),
            "supplier": "Salsas de la Casa",
        },
        {
            "sku": "INS-HUEVO-UND",
            "name": "Huevo",
            "base_unit": "und",
            "cost": Decimal("550.00"),
            "yield_factor": 1.0,
            "stock_main": Decimal("150.000"),
            "min_stock_main": Decimal("40.000"),
            "stock_norte": Decimal("90.000"),
            "min_stock_norte": Decimal("30.000"),
            "supplier": "Avícola del Campo",
        },
        {
            "sku": "INS-ACEITE-LT",
            "name": "Aceite Vegetal",
            "base_unit": "lt",
            "cost": Decimal("9800.00"),
            "yield_factor": 1.0,
            "stock_main": Decimal("20.000"),
            "min_stock_main": Decimal("6.000"),
            "stock_norte": Decimal("12.000"),
            "min_stock_norte": Decimal("5.000"),
            "supplier": "Distribuidora Mayorista",
        },
    ],
    "autospa": [
        {
            "sku": "QUI-SHAMP-LT",
            "name": "Shampoo Automotriz pH Neutro",
            "base_unit": "lt",
            "cost": Decimal("18000.00"),
            "yield_factor": 1.0,
            "stock_main": Decimal("25.000"),
            "min_stock_main": Decimal("8.000"),
            "supplier": "Químicos AutoPro",
        },
        {
            "sku": "QUI-CERA-LT",
            "name": "Cera Carnauba Líquida",
            "base_unit": "lt",
            "cost": Decimal("42000.00"),
            "yield_factor": 0.98,
            "stock_main": Decimal("1.100"),
            "min_stock_main": Decimal("3.000"),  # Alerta stock bajo
            "supplier": "DetailSupply Colombia",
        },
        {
            "sku": "QUI-SILI-LT",
            "name": "Silicona Interior",
            "base_unit": "lt",
            "cost": Decimal("21000.00"),
            "yield_factor": 1.0,
            "stock_main": Decimal("9.000"),
            "min_stock_main": Decimal("3.000"),
            "supplier": "Químicos AutoPro",
        },
    ],
}

# Recetas REAL por nombre de producto -> lista de (sku_insumo, cantidad, unidad_receta)
RECIPES_SEED: Dict[str, List[Dict[str, Any]]] = {
    "Salchipapa Especial FastOps": [
        {"sku": "INS-PAPA-KG", "qty": Decimal("250"), "unit": "g"},
        {"sku": "INS-SALCH-KG", "qty": Decimal("150"), "unit": "g"},
        {"sku": "INS-QUESO-KG", "qty": Decimal("40"), "unit": "g"},
        {"sku": "INS-TOC-KG", "qty": Decimal("35"), "unit": "g"},
        {"sku": "INS-BBQ-LT", "qty": Decimal("30"), "unit": "ml"},
    ],
    "Hamburguesa Artesanal Doble": [
        {"sku": "INS-PAN-UND", "qty": Decimal("1"), "unit": "und"},
        {"sku": "INS-CARNE-KG", "qty": Decimal("300"), "unit": "g"},
        {"sku": "INS-QUESO-KG", "qty": Decimal("45"), "unit": "g"},
        {"sku": "INS-TOC-KG", "qty": Decimal("30"), "unit": "g"},
        {"sku": "INS-BBQ-LT", "qty": Decimal("20"), "unit": "ml"},
    ],
    "Perro Caliente Premium": [
        {"sku": "INS-PAN-UND", "qty": Decimal("1"), "unit": "und"},
        {"sku": "INS-SALCH-KG", "qty": Decimal("120"), "unit": "g"},
        {"sku": "INS-QUESO-KG", "qty": Decimal("30"), "unit": "g"},
        {"sku": "INS-TOC-KG", "qty": Decimal("20"), "unit": "g"},
        {"sku": "INS-BBQ-LT", "qty": Decimal("20"), "unit": "ml"},
    ],
    "Costillas BBQ 350g": [
        {"sku": "INS-COST-KG", "qty": Decimal("350"), "unit": "g"},
        {"sku": "INS-BBQ-LT", "qty": Decimal("60"), "unit": "ml"},
        {"sku": "INS-PAPA-KG", "qty": Decimal("180"), "unit": "g"},
        {"sku": "INS-ACEITE-LT", "qty": Decimal("25"), "unit": "ml"},
    ],
    "Papas Fritas con Cheddar": [
        {"sku": "INS-PAPA-KG", "qty": Decimal("280"), "unit": "g"},
        {"sku": "INS-QUESO-KG", "qty": Decimal("50"), "unit": "g"},
        {"sku": "INS-TOC-KG", "qty": Decimal("25"), "unit": "g"},
        {"sku": "INS-ACEITE-LT", "qty": Decimal("30"), "unit": "ml"},
    ],
    # Servicios AutoSpa (consumo químico)
    "Lavado General Automóvil": [
        {"sku": "QUI-SHAMP-LT", "qty": Decimal("80"), "unit": "ml"},
        {"sku": "QUI-SILI-LT", "qty": Decimal("30"), "unit": "ml"},
    ],
    "Lavado General Camioneta / SUV": [
        {"sku": "QUI-SHAMP-LT", "qty": Decimal("120"), "unit": "ml"},
        {"sku": "QUI-SILI-LT", "qty": Decimal("45"), "unit": "ml"},
    ],
    "Polichado y Encerado Express": [
        {"sku": "QUI-SHAMP-LT", "qty": Decimal("100"), "unit": "ml"},
        {"sku": "QUI-CERA-LT", "qty": Decimal("150"), "unit": "ml"},
    ],
    "Lavado de Motor y Cojinería": [
        {"sku": "QUI-SHAMP-LT", "qty": Decimal("150"), "unit": "ml"},
        {"sku": "QUI-SILI-LT", "qty": Decimal("80"), "unit": "ml"},
    ],
}

MODIFIERS_SEED: Dict[str, List[Dict[str, Any]]] = {
    "cholados": [
        {
            "name": "Bola de Helado Extra",
            "description": "Porción extra de helado artesanal de vainilla o fresa",
            "extra_price": Decimal("3500.00"),
            "ingredient_sku": None,
        },
        {
            "name": "Queso Costeño Rallado",
            "description": "Adición generosa de queso rallado fresco",
            "extra_price": Decimal("2500.00"),
            "ingredient_sku": None,
        },
        {
            "name": "Leche Condensada Extra",
            "description": "Bañado adicional de lechera",
            "extra_price": Decimal("1500.00"),
            "ingredient_sku": None,
        },
    ],
    "fastops": [
        {
            "name": "Queso Cheddar Extra",
            "description": "Porción adicional de queso cheddar fundido (30g)",
            "extra_price": Decimal("3500.00"),
            "ingredient_sku": "INS-QUESO-KG",
            "qty": Decimal("0.030"),
            "unit": "kg",
        },
        {
            "name": "Tocineta Crispy",
            "description": "Extra tocineta ahumada crocante (35g)",
            "extra_price": Decimal("4500.00"),
            "ingredient_sku": "INS-TOC-KG",
            "qty": Decimal("0.035"),
            "unit": "kg",
        },
        {
            "name": "Huevo Frito",
            "description": "Huevo frito a la plancha (1 und)",
            "extra_price": Decimal("2500.00"),
            "ingredient_sku": "INS-HUEVO-UND",
            "qty": Decimal("1.000"),
            "unit": "und",
        },
        {
            "name": "Salsa de la Casa Extra",
            "description": "Ración adicional de salsa BBQ / de la casa (30ml)",
            "extra_price": Decimal("1500.00"),
            "ingredient_sku": "INS-BBQ-LT",
            "qty": Decimal("0.030"),
            "unit": "lt",
        },
    ]
}

PROMOTIONS_SEED: Dict[str, List[Dict[str, Any]]] = {
    "cholados": [
        {
            "code": "CHOLADO15",
            "name": "15% OFF Tarde Valluna",
            "description": "15% de descuento en compras desde $20.000 COP",
            "discount_type": "percentage",
            "discount_value": Decimal("15.00"),
            "min_order_amount": Decimal("20000.00"),
            "target_segment": "all",
            "min_loyalty_orders": 0,
        },
        {
            "code": "VUELVE20",
            "name": "20% Reactivación Clientes en Riesgo",
            "description": "Cupón para recuperar clientes frecuentes que llevan +21 días sin venir",
            "discount_type": "percentage",
            "discount_value": Decimal("20.00"),
            "min_order_amount": Decimal("12000.00"),
            "target_segment": "at_risk",
            "min_loyalty_orders": 2,
        },
        {
            "code": "VIP3000",
            "name": "Bono $3.000 Clientes VIP",
            "description": "Descuento directo para nuestros clientes más fieles",
            "discount_type": "fixed",
            "discount_value": Decimal("3000.00"),
            "min_order_amount": Decimal("15000.00"),
            "target_segment": "vip",
            "min_loyalty_orders": 5,
        },
    ],
    "fastops": [
        {
            "code": "FASTVIP10",
            "name": "10% Clientes Recurrentes",
            "description": "Beneficio de fidelidad a partir de la 2da compra",
            "discount_type": "percentage",
            "discount_value": Decimal("10.00"),
            "min_order_amount": Decimal("30000.00"),
            "target_segment": "recurrent",
            "min_loyalty_orders": 2,
        },
        {
            "code": "BIENVENIDO4K",
            "name": "$4.000 Regalo 2da Visita",
            "description": "Incentivo para convertir clientes nuevos en recurrentes",
            "discount_type": "fixed",
            "discount_value": Decimal("4000.00"),
            "min_order_amount": Decimal("25000.00"),
            "target_segment": "new",
            "min_loyalty_orders": 0,
        },
    ],
}

CUSTOMERS_SEED: Dict[str, List[Dict[str, Any]]] = {
    "cholados": [
        {
            "phone": "3161002030",
            "full_name": "Natalia Caicedo",
            "email": "natalia.caicedo@ejemplo.com",
            "notes": "Ama el Cholado Supremo con doble queso",
            "loyalty_points": 96,
            "addresses": [
                {"name": "Casa", "address": "Calle 5 # 36-10, San Fernando", "details": "Apto 301", "is_default": True},
            ],
        },
        {
            "phone": "3172003040",
            "full_name": "Sebastián Orozco",
            "email": "sebastian.orozco@ejemplo.com",
            "notes": "Viene los fines de semana en familia",
            "loyalty_points": 54,
            "addresses": [],
        },
        {
            "phone": "3183004050",
            "full_name": "Marcela Rentería",
            "email": "marcela.renteria@ejemplo.com",
            "notes": "Cliente frecuente que lleva 28 días sin volver",
            "loyalty_points": 42,
            "addresses": [],
        },
        {
            "phone": "3194005060",
            "full_name": "Juan Camilo Mina",
            "email": "juanc.mina@ejemplo.com",
            "notes": "Primera compra esta semana",
            "loyalty_points": 16,
            "addresses": [],
        },
    ],
    "fastops": [
        {
            "phone": "3001112233",
            "full_name": "María Fernanda López",
            "email": "maria.lopez@ejemplo.com",
            "notes": "Cliente frecuente domicilios",
            "addresses": [
                {"name": "Casa", "address": "Calle 52 # 14-28", "details": "Apto 402", "is_default": True},
                {"name": "Oficina", "address": "Carrera 13 # 93-40", "details": "Piso 6", "is_default": False},
            ],
        },
        {
            "phone": "3114445566",
            "full_name": "Diego Alejandro Ruiz",
            "email": "diego.ruiz@ejemplo.com",
            "notes": "Prefiere salsa aparte",
            "addresses": [
                {"name": "Apartamento", "address": "Calle 108 # 19-15", "details": "Torre 2, Apto 801", "is_default": True},
            ],
        },
        {
            "phone": "3207778899",
            "full_name": "Valentina Castro",
            "email": "valentina.castro@ejemplo.com",
            "notes": "",
            "addresses": [
                {"name": "Casa", "address": "Transversal 24 # 46-12", "details": "Casa 3", "is_default": True},
            ],
        },
    ],
    "autospa": [
        {
            "phone": "3152223344",
            "full_name": "Carlos Andrés Navarro",
            "email": "carlos.navarro@ejemplo.com",
            "notes": "Mazda CX-5 Blanca - ABC123",
            "addresses": [
                {"name": "Casa", "address": "Calle 140 # 11-50", "details": "Conjunto Los Pinos", "is_default": True},
            ],
        },
        {
            "phone": "3185556677",
            "full_name": "Sofía Herrera",
            "email": "sofia.herrera@ejemplo.com",
            "notes": "Renault Duster Gris - XYZ789",
            "addresses": [
                {"name": "Oficina", "address": "Carrera 7 # 127-48", "details": "Sótano 2", "is_default": True},
            ],
        },
    ],
}


def load_json(filename: str) -> Dict[str, Any]:
    path = DATA_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Archivo de seed no encontrado: {path}")
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def conversion_factor(from_unit: str, to_unit: str) -> Decimal:
    if from_unit == to_unit:
        return Decimal("1")
    for conv in UNIT_CONVERSIONS:
        if conv["from_unit"] == from_unit and conv["to_unit"] == to_unit:
            return Decimal(str(conv["factor"]))
    return Decimal("1")


def print_dry_run_summary(company_filter: str) -> None:
    companies = load_json("companies.json")["companies"]
    branches = load_json("branches.json")["branches"]
    users = load_json("users.json")["users"]
    categories = load_json("categories.json")["categories"]
    products = load_json("products.json")["products"]

    if company_filter != "all":
        companies = [c for c in companies if c["slug"] == company_filter]

    print("=== DRY RUN: Master Seed ===")
    print(f"Filtro compañía: {company_filter}")
    print(f"Conversiones de unidad: {len(UNIT_CONVERSIONS)}")
    print("RBAC global: sincronizado desde RBACSyncService (app/core/rbac_defaults.py)")

    for comp in companies:
        slug = comp["slug"]
        c_branches = [b for b in branches if b["company_slug"] == slug]
        c_users = [u for u in users if u["company_slug"] == slug]
        c_cats = [c for c in categories if c["company_slug"] == slug]
        c_prods = [p for p in products if p["company_slug"] == slug]
        c_ings = INGREDIENTS_SEED.get(slug, [])
        c_mods = MODIFIERS_SEED.get(slug, [])
        c_promos = PROMOTIONS_SEED.get(slug, [])
        c_custs = CUSTOMERS_SEED.get(slug, [])
        low_stock = [i["name"] for i in c_ings if i["stock_main"] <= i["min_stock_main"]]

        print(f"\n-> Tenant: {comp['name']} (slug={slug}, vertical={comp['business_type']})")
        print(f"   Módulos activos ({len(comp['enabled_modules'])}): {', '.join(comp['enabled_modules'])}")
        print(f"   Sucursales: {len(c_branches)} | Usuarios: {len(c_users)} | Categorías: {len(c_cats)}")
        print(f"   Insumos RAW: {len(c_ings)} (bajo stock inicial: {', '.join(low_stock) or 'ninguno'})")
        print(
            f"   Productos/Servicios: {len(c_prods)} | Modificadores: {len(c_mods)} | "
            f"Promos CRM: {len(c_promos)} | Clientes: {len(c_custs)}"
        )
        print(
            f"   Órdenes demo: "
            f"{'9 (incluye Wompi + CRM RFM) + Caja abierta' if slug == 'cholados' else '6 + Caja abierta (MAIN)' if slug == 'fastops' else '2 (SEDE1)'}"
        )

    print("\nDry run completado. No se realizó ninguna modificación en base de datos.")


class MasterSeeder:
    """Seeder multi-tenant e idempotente para FastOps SaaS."""

    def __init__(self, session, company_filter: str = "all"):
        self.session = session
        self.company_filter = company_filter

    async def clean_database(self) -> None:
        from sqlalchemy import text

        print("Limpiando base de datos (--reset)...")
        bind = self.session.get_bind()
        dialect_name = bind.dialect.name if bind is not None else ""

        if dialect_name == "postgresql":
            existing_res = await self.session.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
            existing = {row[0] for row in existing_res.fetchall()}
            to_truncate = [t for t in RESET_TABLES_ORDER if t in existing]
            if to_truncate:
                joined = ", ".join(f'"{t}"' for t in to_truncate)
                await self.session.execute(
                    text(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE")
                )
        else:
            # Fallback seguro (ej. SQLite): romper FK circular products.active_recipe_id
            await self.session.execute(text("UPDATE products SET active_recipe_id = NULL"))
            for table in RESET_TABLES_ORDER:
                try:
                    await self.session.execute(text(f'DELETE FROM "{table}"'))
                except Exception:
                    pass

        await self.session.commit()
        print("Base de datos limpia.")

    async def seed_unit_conversions(self) -> int:
        from sqlmodel import select
        from app.models import UnitConversion

        created = 0
        for conv in UNIT_CONVERSIONS:
            res = await self.session.execute(
                select(UnitConversion).where(
                    UnitConversion.from_unit == conv["from_unit"],
                    UnitConversion.to_unit == conv["to_unit"],
                )
            )
            if not res.scalar_one_or_none():
                self.session.add(
                    UnitConversion(
                        id=uuid.uuid4(),
                        from_unit=conv["from_unit"],
                        to_unit=conv["to_unit"],
                        factor=conv["factor"],
                    )
                )
                created += 1
        await self.session.commit()
        print(f"Conversiones de unidad: {created} nuevas (total base: {len(UNIT_CONVERSIONS)}).")
        return created

    async def run(self, reset: bool = False) -> None:
        from app.services.rbac_sync_service import RBACSyncService

        if reset:
            await self.clean_database()

        # 1. RBAC global como fuente única de verdad
        rbac_sync = RBACSyncService(self.session)
        rbac_stats = await rbac_sync.sync_global_metadata()
        print(f"RBAC global sincronizado: {rbac_stats}")

        # 2. Conversiones de unidades estándar
        await self.seed_unit_conversions()

        # 3. Cargar JSON
        companies_data = load_json("companies.json")["companies"]
        branches_data = load_json("branches.json")["branches"]
        users_data = load_json("users.json")["users"]
        categories_data = load_json("categories.json")["categories"]
        products_data = load_json("products.json")["products"]

        if self.company_filter != "all":
            companies_data = [c for c in companies_data if c["slug"] == self.company_filter]
            if not companies_data:
                raise ValueError(f"Compañía '{self.company_filter}' no encontrada en companies.json")

        for comp_raw in companies_data:
            slug = comp_raw["slug"]
            print(f"\n=== Seeding tenant: {comp_raw['name']} ({slug}) ===")

            company = await self._seed_company_and_subscription(comp_raw)
            roles_created = await rbac_sync.initialize_company_roles(company.id)
            await self.session.commit()
            print(f"  Roles inicializados: {roles_created} nuevos")

            role_map = await self._get_role_map(company.id)
            branch_map = await self._seed_branches(
                company.id, [b for b in branches_data if b["company_slug"] == slug]
            )
            user_map = await self._seed_users(
                company.id,
                [u for u in users_data if u["company_slug"] == slug],
                role_map,
                branch_map,
            )
            category_map = await self._seed_categories(
                company.id, [c for c in categories_data if c["company_slug"] == slug]
            )
            ingredient_map = await self._seed_ingredients(
                company.id,
                slug,
                category_map,
                branch_map,
                user_map.get("admin"),
            )
            product_map = await self._seed_products_and_recipes(
                company.id,
                slug,
                [p for p in products_data if p["company_slug"] == slug],
                category_map,
                ingredient_map,
                branch_map,
                user_map.get("admin"),
            )
            modifier_map = await self._seed_modifiers(company.id, slug, ingredient_map)
            promo_map = await self._seed_promotions(company.id, slug)
            customer_map = await self._seed_customers(company.id, slug)

            if slug == "cholados":
                await self._seed_cholados_operations(
                    company.id, branch_map, user_map, product_map, modifier_map, promo_map, customer_map
                )
            elif slug == "fastops":
                await self._seed_fastops_operations(
                    company.id, branch_map, user_map, product_map, modifier_map, customer_map
                )
            elif slug == "autospa":
                await self._seed_autospa_operations(
                    company.id, branch_map, user_map, product_map, customer_map
                )

        print("\nSeed completado correctamente.")

    async def _seed_company_and_subscription(self, comp_raw: Dict[str, Any]):
        from sqlmodel import select
        from app.models import Company, Subscription

        comp_data = {k: v for k, v in comp_raw.items() if k != "subscription"}
        sub_data = comp_raw.get("subscription", {})

        res = await self.session.execute(
            select(Company).where(Company.slug == comp_data["slug"])
        )
        company = res.scalar_one_or_none()
        if not company:
            company = Company(**comp_data)
            self.session.add(company)
            await self.session.commit()
            await self.session.refresh(company)
            print(f"  Compañía creada: {company.name} (id={company.id})")
        else:
            # Mantener metadata vertical actualizada de forma no destructiva
            company.business_type = comp_data.get("business_type", company.business_type)
            company.enabled_modules = comp_data.get("enabled_modules", company.enabled_modules)
            self.session.add(company)
            await self.session.commit()
            print(f"  Compañía existente: {company.name} (id={company.id})")

        sub_res = await self.session.execute(
            select(Subscription).where(Subscription.company_id == company.id)
        )
        if not sub_res.scalar_one_or_none():
            now = datetime.utcnow()
            self.session.add(
                Subscription(
                    company_id=company.id,
                    plan=sub_data.get("plan", company.plan),
                    status=sub_data.get("status", "active"),
                    started_at=now,
                    current_period_start=now,
                    current_period_end=now + timedelta(days=30),
                    amount=float(sub_data.get("amount", 0)),
                    currency=sub_data.get("currency", "COP"),
                )
            )
            await self.session.commit()
        return company

    async def _get_role_map(self, company_id: int) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import Role

        res = await self.session.execute(select(Role).where(Role.company_id == company_id))
        return {role.code: role for role in res.scalars().all()}

    async def _seed_branches(self, company_id: int, items: List[Dict[str, Any]]) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import Branch

        branch_map: Dict[str, Branch] = {}
        for item in items:
            res = await self.session.execute(
                select(Branch).where(Branch.company_id == company_id, Branch.code == item["code"])
            )
            branch = res.scalar_one_or_none()
            if not branch:
                branch = Branch(
                    company_id=company_id,
                    code=item["code"],
                    name=item["name"],
                    address=item.get("address"),
                    phone=item.get("phone"),
                    is_main=item.get("is_main", False),
                    is_active=item.get("is_active", True),
                )
                self.session.add(branch)
                await self.session.commit()
                await self.session.refresh(branch)
            branch_map[branch.code] = branch
        print(f"  Sucursales listas: {', '.join(branch_map.keys())}")
        return branch_map

    async def _seed_users(
        self,
        company_id: int,
        items: List[Dict[str, Any]],
        role_map: Dict[str, Any],
        branch_map: Dict[str, Any],
    ) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import User
        from app.utils.security import get_password_hash

        user_map: Dict[str, User] = {}
        for item in items:
            res = await self.session.execute(
                select(User).where(User.company_id == company_id, User.username == item["username"])
            )
            user = res.scalar_one_or_none()
            role = role_map.get(item["role_code"])
            branch = branch_map.get(item["branch_code"]) if item.get("branch_code") else None
            if not user:
                user = User(
                    company_id=company_id,
                    branch_id=branch.id if branch else None,
                    role_id=role.id if role else None,
                    username=item["username"],
                    email=item["email"],
                    hashed_password=get_password_hash(item["password"]),
                    full_name=item.get("full_name"),
                    role=item["role_code"],
                    is_active=item.get("is_active", True),
                )
                self.session.add(user)
                await self.session.commit()
                await self.session.refresh(user)
            user_map[user.username] = user
        print(f"  Usuarios listos: {', '.join(user_map.keys())}")
        return user_map

    async def _seed_categories(self, company_id: int, items: List[Dict[str, Any]]) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import Category

        cat_map: Dict[str, Category] = {}
        for item in items:
            res = await self.session.execute(
                select(Category).where(
                    Category.company_id == company_id, Category.name == item["name"]
                )
            )
            cat = res.scalar_one_or_none()
            if not cat:
                cat = Category(
                    company_id=company_id,
                    name=item["name"],
                    description=item.get("description"),
                    is_active=item.get("is_active", True),
                )
                self.session.add(cat)
                await self.session.commit()
                await self.session.refresh(cat)
            cat_map[cat.name] = cat
        print(f"  Categorías listas: {len(cat_map)}")
        return cat_map

    async def _seed_ingredients(
        self,
        company_id: int,
        slug: str,
        category_map: Dict[str, Any],
        branch_map: Dict[str, Any],
        admin_user: Optional[Any],
    ) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import (
            Ingredient,
            IngredientBatch,
            IngredientInventory,
            IngredientTransaction,
        )
        from app.models.ingredient import IngredientType

        ing_cat = category_map.get("Materia Prima") or category_map.get("Insumos de Lavado")
        ing_map: Dict[str, Ingredient] = {}
        defs = INGREDIENTS_SEED.get(slug, [])

        for item in defs:
            res = await self.session.execute(
                select(Ingredient).where(
                    Ingredient.company_id == company_id, Ingredient.sku == item["sku"]
                )
            )
            ing = res.scalar_one_or_none()
            if not ing:
                ing = Ingredient(
                    id=uuid.uuid4(),
                    company_id=company_id,
                    category_id=ing_cat.id if ing_cat else None,
                    name=item["name"],
                    sku=item["sku"],
                    base_unit=item["base_unit"],
                    current_cost=item["cost"],
                    last_cost=item["cost"],
                    yield_factor=item["yield_factor"],
                    ingredient_type=IngredientType.RAW,
                    is_active=True,
                )
                self.session.add(ing)
                await self.session.commit()
                await self.session.refresh(ing)

            for b_code, branch in branch_map.items():
                stock_key = "stock_norte" if b_code == "NORTE" else "stock_main"
                min_key = "min_stock_norte" if b_code == "NORTE" else "min_stock_main"
                qty = item.get(stock_key, item["stock_main"])
                min_qty = item.get(min_key, item["min_stock_main"])

                inv_res = await self.session.execute(
                    select(IngredientInventory).where(
                        IngredientInventory.branch_id == branch.id,
                        IngredientInventory.ingredient_id == ing.id,
                    )
                )
                inv = inv_res.scalar_one_or_none()
                if not inv:
                    inv = IngredientInventory(
                        id=uuid.uuid4(),
                        branch_id=branch.id,
                        ingredient_id=ing.id,
                        stock=qty,
                        min_stock=min_qty,
                        max_stock=min_qty * Decimal("6"),
                    )
                    self.session.add(inv)
                    await self.session.flush()

                    self.session.add(
                        IngredientBatch(
                            id=uuid.uuid4(),
                            ingredient_id=ing.id,
                            branch_id=branch.id,
                            quantity_initial=qty,
                            quantity_remaining=qty,
                            cost_per_unit=item["cost"],
                            total_cost=(qty * item["cost"]).quantize(Decimal("0.01")),
                            acquired_at=datetime.utcnow() - timedelta(days=3),
                            is_active=qty > 0,
                            supplier=item.get("supplier"),
                        )
                    )
                    self.session.add(
                        IngredientTransaction(
                            id=uuid.uuid4(),
                            inventory_id=inv.id,
                            transaction_type="IN",
                            quantity=qty,
                            balance_after=qty,
                            reference_id="SEED-INIT",
                            reason="Carga inicial de semilla FIFO",
                            user_id=admin_user.id if admin_user else None,
                        )
                    )
                    await self.session.commit()

            ing_map[ing.sku] = ing

        print(f"  Insumos RAW + lotes FIFO listos: {len(ing_map)}")
        return ing_map

    async def _seed_products_and_recipes(
        self,
        company_id: int,
        slug: str,
        items: List[Dict[str, Any]],
        category_map: Dict[str, Any],
        ingredient_map: Dict[str, Any],
        branch_map: Dict[str, Any],
        admin_user: Optional[Any],
    ) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import (
            Ingredient,
            IngredientBatch,
            IngredientInventory,
            IngredientTransaction,
            Product,
            Recipe,
            RecipeItem,
        )
        from app.models.ingredient import IngredientType

        product_map: Dict[str, Product] = {}

        for item in items:
            cat = category_map.get(item["category_name"])
            res = await self.session.execute(
                select(Product).where(
                    Product.company_id == company_id,
                    Product.name == item["name"],
                    Product.is_active == True,
                )
            )
            product = res.scalar_one_or_none()
            if not product:
                product = Product(
                    company_id=company_id,
                    category_id=cat.id if cat else None,
                    name=item["name"],
                    description=item.get("description"),
                    price=Decimal(str(item["price"])),
                    tax_rate=Decimal(str(item.get("tax_rate", 0))),
                    is_active=True,
                )
                self.session.add(product)
                await self.session.commit()
                await self.session.refresh(product)

            # Crear receta si el producto aún no tiene receta activa
            if not product.active_recipe_id:
                if item.get("is_direct_sale"):
                    # Puente 1:1 MERCHANDISE + receta AUTO
                    sku = item["sku"]
                    unit_cost = Decimal(str(item.get("unit_cost", 0)))
                    init_stock = Decimal(str(item.get("initial_stock", 24)))
                    min_stock = Decimal(str(item.get("min_stock", 6)))

                    ing_res = await self.session.execute(
                        select(Ingredient).where(
                            Ingredient.company_id == company_id, Ingredient.sku == sku
                        )
                    )
                    merch = ing_res.scalar_one_or_none()
                    if not merch:
                        merch = Ingredient(
                            id=uuid.uuid4(),
                            company_id=company_id,
                            category_id=cat.id if cat else None,
                            name=product.name,
                            sku=sku,
                            base_unit="und",
                            current_cost=unit_cost,
                            last_cost=unit_cost,
                            yield_factor=1.0,
                            ingredient_type=IngredientType.MERCHANDISE,
                            is_active=True,
                        )
                        self.session.add(merch)
                        await self.session.commit()
                        await self.session.refresh(merch)

                    for branch in branch_map.values():
                        inv_res = await self.session.execute(
                            select(IngredientInventory).where(
                                IngredientInventory.branch_id == branch.id,
                                IngredientInventory.ingredient_id == merch.id,
                            )
                        )
                        if not inv_res.scalar_one_or_none():
                            inv = IngredientInventory(
                                id=uuid.uuid4(),
                                branch_id=branch.id,
                                ingredient_id=merch.id,
                                stock=init_stock,
                                min_stock=min_stock,
                                max_stock=init_stock * Decimal("3"),
                            )
                            self.session.add(inv)
                            await self.session.flush()
                            self.session.add(
                                IngredientBatch(
                                    id=uuid.uuid4(),
                                    ingredient_id=merch.id,
                                    branch_id=branch.id,
                                    quantity_initial=init_stock,
                                    quantity_remaining=init_stock,
                                    cost_per_unit=unit_cost,
                                    total_cost=(init_stock * unit_cost).quantize(Decimal("0.01")),
                                    acquired_at=datetime.utcnow() - timedelta(days=2),
                                    is_active=True,
                                    supplier="Distribuidora de Bebidas",
                                )
                            )
                            self.session.add(
                                IngredientTransaction(
                                    id=uuid.uuid4(),
                                    inventory_id=inv.id,
                                    transaction_type="IN",
                                    quantity=init_stock,
                                    balance_after=init_stock,
                                    reference_id="SEED-BEV",
                                    reason="Carga inicial bebida venta directa",
                                    user_id=admin_user.id if admin_user else None,
                                )
                            )

                    recipe = Recipe(
                        id=uuid.uuid4(),
                        company_id=company_id,
                        product_id=product.id,
                        name=f"Auto - {product.name}",
                        version=1,
                        is_active=True,
                        recipe_type="AUTO",
                        batch_yield=1.0,
                        total_cost=unit_cost.quantize(Decimal("0.01")),
                        preparation_time=1,
                    )
                    self.session.add(recipe)
                    await self.session.flush()
                    self.session.add(
                        RecipeItem(
                            id=uuid.uuid4(),
                            recipe_id=recipe.id,
                            ingredient_id=merch.id,
                            company_id=company_id,
                            gross_quantity=Decimal("1.0000"),
                            net_quantity=Decimal("1.0000"),
                            measure_unit="und",
                            calculated_cost=unit_cost.quantize(Decimal("0.01")),
                        )
                    )
                    product.active_recipe_id = recipe.id
                    self.session.add(product)
                    await self.session.commit()
                    ingredient_map[sku] = merch

                elif product.name in RECIPES_SEED:
                    recipe = Recipe(
                        id=uuid.uuid4(),
                        company_id=company_id,
                        product_id=product.id,
                        name=f"Receta Estándar - {product.name}",
                        version=1,
                        is_active=True,
                        recipe_type="REAL",
                        batch_yield=1.0,
                        total_cost=Decimal("0.00"),
                        preparation_time=int(item.get("prep_time", 10)),
                    )
                    self.session.add(recipe)
                    await self.session.flush()

                    total_cost = Decimal("0.00")
                    for r_item in RECIPES_SEED[product.name]:
                        ing = ingredient_map.get(r_item["sku"])
                        if not ing:
                            continue
                        qty = r_item["qty"]
                        unit = r_item["unit"]
                        factor = conversion_factor(unit, ing.base_unit)
                        qty_in_base = qty * factor
                        line_cost = (qty_in_base * ing.current_cost).quantize(Decimal("0.01"))
                        net_qty = (qty * Decimal(str(ing.yield_factor))).quantize(Decimal("0.0001"))

                        self.session.add(
                            RecipeItem(
                                id=uuid.uuid4(),
                                recipe_id=recipe.id,
                                ingredient_id=ing.id,
                                company_id=company_id,
                                gross_quantity=qty,
                                net_quantity=net_qty,
                                measure_unit=unit,
                                calculated_cost=line_cost,
                            )
                        )
                        total_cost += line_cost

                    recipe.total_cost = total_cost.quantize(Decimal("0.01"))
                    product.active_recipe_id = recipe.id
                    self.session.add(recipe)
                    self.session.add(product)
                    await self.session.commit()

            product_map[product.name] = product

        print(f"  Productos/Servicios + Recetas listos ({slug}): {len(product_map)}")
        return product_map

    async def _seed_modifiers(
        self, company_id: int, slug: str, ingredient_map: Dict[str, Any]
    ) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import ModifierRecipeItem, ProductModifier

        mod_map: Dict[str, ProductModifier] = {}
        for item in MODIFIERS_SEED.get(slug, []):
            res = await self.session.execute(
                select(ProductModifier).where(
                    ProductModifier.company_id == company_id,
                    ProductModifier.name == item["name"],
                )
            )
            mod = res.scalar_one_or_none()
            if not mod:
                mod = ProductModifier(
                    company_id=company_id,
                    name=item["name"],
                    description=item.get("description"),
                    extra_price=item["extra_price"],
                    is_active=True,
                )
                self.session.add(mod)
                await self.session.flush()

                ing = ingredient_map.get(item["ingredient_sku"]) if item.get("ingredient_sku") else None
                if ing:
                    self.session.add(
                        ModifierRecipeItem(
                            modifier_id=mod.id,
                            ingredient_id=ing.id,
                            quantity=item["qty"],
                            unit=item["unit"],
                        )
                    )
                await self.session.commit()
                await self.session.refresh(mod)
            mod_map[mod.name] = mod

        if mod_map:
            print(f"  Modificadores listos: {len(mod_map)}")
        return mod_map

    async def _seed_promotions(self, company_id: int, slug: str) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import Promotion

        promo_map: Dict[str, Promotion] = {}
        for item in PROMOTIONS_SEED.get(slug, []):
            res = await self.session.execute(
                select(Promotion).where(
                    Promotion.company_id == company_id, Promotion.code == item["code"]
                )
            )
            promo = res.scalar_one_or_none()
            if not promo:
                promo = Promotion(
                    company_id=company_id,
                    code=item["code"],
                    name=item["name"],
                    description=item.get("description"),
                    discount_type=item["discount_type"],
                    discount_value=item["discount_value"],
                    min_order_amount=item["min_order_amount"],
                    target_segment=item.get("target_segment", "all"),
                    min_loyalty_orders=item.get("min_loyalty_orders", 0),
                    is_active=True,
                )
                self.session.add(promo)
                await self.session.commit()
                await self.session.refresh(promo)
            promo_map[promo.code] = promo

        if promo_map:
            print(f"  Promociones CRM listas: {', '.join(promo_map.keys())}")
        return promo_map

    async def _seed_customers(self, company_id: int, slug: str) -> Dict[str, Any]:
        from sqlmodel import select
        from app.models import Customer, CustomerAddress

        cust_map: Dict[str, Customer] = {}
        for item in CUSTOMERS_SEED.get(slug, []):
            res = await self.session.execute(
                select(Customer).where(
                    Customer.company_id == company_id, Customer.phone == item["phone"]
                )
            )
            cust = res.scalar_one_or_none()
            if not cust:
                cust = Customer(
                    company_id=company_id,
                    phone=item["phone"],
                    full_name=item["full_name"],
                    email=item.get("email"),
                    notes=item.get("notes"),
                    loyalty_points=int(item.get("loyalty_points", 0)),
                    is_active=True,
                )
                self.session.add(cust)
                await self.session.flush()

                for addr in item.get("addresses", []):
                    self.session.add(
                        CustomerAddress(
                            customer_id=cust.id,
                            name=addr["name"],
                            address=addr["address"],
                            details=addr.get("details"),
                            is_default=addr.get("is_default", False),
                        )
                    )
                await self.session.commit()
                await self.session.refresh(cust)
            cust_map[cust.phone] = cust

        print(f"  Clientes CRM listos: {len(cust_map)}")
        return cust_map

    async def _create_order_with_items(
        self,
        *,
        company_id: int,
        branch_id: int,
        cashier_id: int,
        order_number: str,
        status: Any,
        delivery_type: str,
        lines: List[Dict[str, Any]],
        product_map: Dict[str, Any],
        modifier_map: Dict[str, Any],
        created_at: datetime,
        customer: Optional[Any] = None,
        delivery_address: Optional[str] = None,
        delivery_fee: Decimal = Decimal("0.00"),
        delivery_person_id: Optional[int] = None,
        customer_notes: Optional[str] = None,
        payment_method: Optional[Any] = None,
        tx_ref: Optional[str] = None,
        discount_total: Decimal = Decimal("0.00"),
        promotion: Optional[Any] = None,
    ) -> Decimal:
        from app.models import Order, OrderItem, OrderItemModifier, Payment, PaymentStatus

        subtotal = Decimal("0.00")
        tax_total = Decimal("0.00")
        prepared_lines: List[Dict[str, Any]] = []

        for line in lines:
            product = product_map[line["product"]]
            qty = Decimal(str(line["qty"]))
            mod_objs = [modifier_map[name] for name in line.get("modifiers", []) if name in modifier_map]
            mods_extra = sum((Decimal(str(m.extra_price)) for m in mod_objs), Decimal("0.00"))
            unit_price = Decimal(str(product.price)) + mods_extra
            line_sub = (unit_price * qty).quantize(Decimal("0.01"))
            line_tax = (line_sub * Decimal(str(product.tax_rate))).quantize(Decimal("0.01"))
            subtotal += line_sub
            tax_total += line_tax
            prepared_lines.append(
                {
                    "product": product,
                    "qty": qty,
                    "unit_price": unit_price,
                    "tax": line_tax,
                    "subtotal": line_sub,
                    "notes": line.get("notes"),
                    "mods": mod_objs,
                }
            )

        disc = min(discount_total, subtotal).quantize(Decimal("0.01"))
        if subtotal > 0 and disc > 0:
            tax_total = (tax_total * ((subtotal - disc) / subtotal)).quantize(Decimal("0.01"))
        total = ((subtotal - disc) + tax_total + delivery_fee).quantize(Decimal("0.01"))
        order = Order(
            company_id=company_id,
            branch_id=branch_id,
            order_number=order_number,
            status=status,
            subtotal=subtotal,
            discount_total=disc,
            tax_total=tax_total,
            total=total,
            promotion_id=promotion.id if promotion else None,
            discount_code=promotion.code if promotion else None,
            customer_id=customer.id if customer else None,
            delivery_type=delivery_type,
            delivery_address=delivery_address,
            delivery_fee=delivery_fee,
            delivery_person_id=delivery_person_id,
            assigned_at=created_at + timedelta(minutes=5) if delivery_person_id else None,
            delivered_at=created_at + timedelta(minutes=35) if status.value == "delivered" else None,
            customer_notes=customer_notes,
            created_at=created_at,
        )
        self.session.add(order)
        await self.session.flush()

        for pl in prepared_lines:
            oi = OrderItem(
                order_id=order.id,
                product_id=pl["product"].id,
                quantity=pl["qty"],
                unit_price=pl["unit_price"],
                tax_amount=pl["tax"],
                subtotal=pl["subtotal"],
                notes=pl["notes"],
            )
            self.session.add(oi)
            await self.session.flush()

            for mod in pl["mods"]:
                self.session.add(
                    OrderItemModifier(
                        order_item_id=oi.id,
                        modifier_id=mod.id,
                        unit_price=mod.extra_price,
                        quantity=1,
                        cost_snapshot=Decimal("0.00"),
                    )
                )

        if payment_method is not None:
            self.session.add(
                Payment(
                    company_id=company_id,
                    branch_id=branch_id,
                    user_id=cashier_id,
                    order_id=order.id,
                    amount=total,
                    method=payment_method,
                    status=PaymentStatus.COMPLETED,
                    transaction_id=tx_ref,
                    created_at=created_at + timedelta(minutes=1),
                )
            )
        return total

    async def _seed_cholados_operations(
        self,
        company_id: int,
        branch_map: Dict[str, Any],
        user_map: Dict[str, Any],
        product_map: Dict[str, Any],
        modifier_map: Dict[str, Any],
        promo_map: Dict[str, Any],
        customer_map: Dict[str, Any],
    ) -> None:
        from sqlmodel import select
        from app.models import CashClosure, CashClosureStatus, Order, OrderCounter, OrderStatus, PaymentMethod

        existing_order = await self.session.execute(
            select(Order).where(Order.company_id == company_id).limit(1)
        )
        if existing_order.scalar_one_or_none():
            print("  Órdenes demo cholados ya existen; se omite duplicación.")
            return

        parque = branch_map["PARQUE"]
        cashier = user_map.get("caja1") or user_map["admin"]
        vip_cust = customer_map.get("3161002030")
        rec_cust = customer_map.get("3172003040")
        risk_cust = customer_map.get("3183004050")
        new_cust = customer_map.get("3194005060")
        promo15 = promo_map.get("CHOLADO15")

        now = datetime.utcnow()
        today_cash = Decimal("0.00")
        today_card = Decimal("0.00")
        today_transfer = Decimal("0.00")

        # 5 compras históricas de Natalia -> Segmento VIP automático
        for idx, days_ago in enumerate([20, 15, 10, 5], start=1):
            await self._create_order_with_items(
                company_id=company_id,
                branch_id=parque.id,
                cashier_id=cashier.id,
                order_number=f"CHO-000{idx}",
                status=OrderStatus.DELIVERED,
                delivery_type="dine_in",
                lines=[
                    {"product": "Cholado Supremo con Helado", "qty": 2, "modifiers": ["Queso Costeño Rallado"]},
                ],
                product_map=product_map,
                modifier_map=modifier_map,
                created_at=now - timedelta(days=days_ago),
                customer=vip_cust,
                payment_method=PaymentMethod.WOMPI if idx % 2 == 0 else PaymentMethod.NEQUI,
                tx_ref=f"WO-HIST-{idx}",
            )

        # 2 compras antiguas (hace 35 y 28 días) de Marcela -> Segmento En Riesgo automático
        for idx, days_ago in enumerate([35, 28], start=5):
            await self._create_order_with_items(
                company_id=company_id,
                branch_id=parque.id,
                cashier_id=cashier.id,
                order_number=f"CHO-000{idx}",
                status=OrderStatus.DELIVERED,
                delivery_type="takeaway",
                lines=[{"product": "Ensalada de Frutas Tropical", "qty": 1}],
                product_map=product_map,
                modifier_map=modifier_map,
                created_at=now - timedelta(days=days_ago),
                customer=risk_cust,
                payment_method=PaymentMethod.CASH,
            )

        # Compra previa hace 7 días de Sebastián + compra hoy con cupón CHOLADO15 y Wompi -> Recurrente
        await self._create_order_with_items(
            company_id=company_id,
            branch_id=parque.id,
            cashier_id=cashier.id,
            order_number="CHO-0007",
            status=OrderStatus.DELIVERED,
            delivery_type="dine_in",
            lines=[{"product": "Cholado Valluno Tradicional", "qty": 2}],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(days=7),
            customer=rec_cust,
            payment_method=PaymentMethod.CARD,
        )

        # Órdenes de HOY (entran al turno abierto de PARQUE)
        today_transfer += await self._create_order_with_items(
            company_id=company_id,
            branch_id=parque.id,
            cashier_id=cashier.id,
            order_number="CHO-0008",
            status=OrderStatus.READY,
            delivery_type="takeaway",
            lines=[
                {"product": "Cholado Supremo con Helado", "qty": 2, "modifiers": ["Bola de Helado Extra"]},
                {"product": "Lulada Valluna Grande", "qty": 1},
            ],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(minutes=25),
            customer=vip_cust,
            payment_method=PaymentMethod.WOMPI,
            tx_ref="WO-TODAY-0008",
            discount_total=Decimal("7425.00"),
            promotion=promo15,
        )
        if promo15:
            promo15.times_used = 1
            self.session.add(promo15)

        today_cash += await self._create_order_with_items(
            company_id=company_id,
            branch_id=parque.id,
            cashier_id=cashier.id,
            order_number="CHO-0009",
            status=OrderStatus.PREPARING,
            delivery_type="dine_in",
            lines=[
                {"product": "Cholado Valluno Tradicional", "qty": 1, "modifiers": ["Leche Condensada Extra"]},
                {"product": "Raspao de Mora y Maracuyá", "qty": 1},
            ],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(minutes=10),
            customer=new_cust,
            payment_method=PaymentMethod.CASH,
            tx_ref="CASH-CHO-0009",
        )

        self.session.add(
            OrderCounter(
                company_id=company_id,
                branch_id=parque.id,
                counter_type="general",
                prefix="CHO-",
                last_value=9,
            )
        )

        initial_cash = Decimal("150000.00")
        expected_total = initial_cash + today_cash + today_card + today_transfer
        self.session.add(
            CashClosure(
                company_id=company_id,
                branch_id=parque.id,
                user_id=cashier.id,
                opened_at=now - timedelta(hours=5),
                initial_cash=initial_cash,
                expected_cash=today_cash,
                expected_card=today_card,
                expected_transfer=today_transfer,
                expected_total=expected_total,
                status=CashClosureStatus.OPEN,
                notes="Turno abierto Cholados El Parque (sin inventario, con Wompi + CRM)",
            )
        )
        await self.session.commit()
        print(
            f"  Órdenes cholados creadas: 9 (incluye Wompi + promo CRM) | Caja abierta PARQUE (COP {expected_total:,.0f})"
        )

    async def _seed_fastops_operations(
        self,
        company_id: int,
        branch_map: Dict[str, Any],
        user_map: Dict[str, Any],
        product_map: Dict[str, Any],
        modifier_map: Dict[str, Any],
        customer_map: Dict[str, Any],
    ) -> None:
        from sqlmodel import select
        from app.models import CashClosure, CashClosureStatus, Order, OrderCounter, OrderStatus, PaymentMethod

        existing_order = await self.session.execute(
            select(Order).where(Order.company_id == company_id).limit(1)
        )
        if existing_order.scalar_one_or_none():
            print("  Órdenes demo fastops ya existen; se omite duplicación.")
            return

        main_branch = branch_map["MAIN"]
        cashier = user_map.get("cajero1") or user_map["admin"]
        delivery_user = user_map.get("domiciliario1")
        cust1 = customer_map.get("3001112233")
        cust2 = customer_map.get("3114445566")
        cust3 = customer_map.get("3207778899")

        now = datetime.utcnow()
        today_cash = Decimal("0.00")
        today_card = Decimal("0.00")
        today_transfer = Decimal("0.00")

        # 1. Hace 2 días - entregada (no entra al turno de hoy)
        await self._create_order_with_items(
            company_id=company_id,
            branch_id=main_branch.id,
            cashier_id=cashier.id,
            order_number="ORD-0001",
            status=OrderStatus.DELIVERED,
            delivery_type="dine_in",
            lines=[
                {"product": "Costillas BBQ 350g", "qty": 1},
                {"product": "Cerveza Club Colombia 330ml", "qty": 2},
            ],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(days=2, hours=2),
            payment_method=PaymentMethod.CARD,
            tx_ref="CARD-9001",
        )

        # 2. Hoy hace 3h - entregada (efectivo)
        today_cash += await self._create_order_with_items(
            company_id=company_id,
            branch_id=main_branch.id,
            cashier_id=cashier.id,
            order_number="ORD-0002",
            status=OrderStatus.DELIVERED,
            delivery_type="takeaway",
            lines=[
                {"product": "Hamburguesa Artesanal Doble", "qty": 2, "modifiers": ["Queso Cheddar Extra"]},
                {"product": "Coca-Cola 400ml", "qty": 2},
            ],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(hours=3),
            customer=cust1,
            payment_method=PaymentMethod.CASH,
            tx_ref="CASH-9002",
        )

        # 3. Hoy hace 45m - lista (Nequi)
        today_transfer += await self._create_order_with_items(
            company_id=company_id,
            branch_id=main_branch.id,
            cashier_id=cashier.id,
            order_number="ORD-0003",
            status=OrderStatus.READY,
            delivery_type="delivery",
            lines=[
                {"product": "Salchipapa Especial FastOps", "qty": 2, "modifiers": ["Tocineta Crispy"]},
                {"product": "Agua Cristal 600ml", "qty": 2},
            ],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(minutes=45),
            customer=cust1,
            delivery_address="Calle 52 # 14-28, Apto 402",
            delivery_fee=Decimal("5000.00"),
            delivery_person_id=delivery_user.id if delivery_user else None,
            payment_method=PaymentMethod.NEQUI,
            tx_ref="NEQUI-9003",
        )

        # 4. Hoy hace 22m - en preparación (tarjeta)
        today_card += await self._create_order_with_items(
            company_id=company_id,
            branch_id=main_branch.id,
            cashier_id=cashier.id,
            order_number="ORD-0004",
            status=OrderStatus.PREPARING,
            delivery_type="dine_in",
            lines=[
                {"product": "Costillas BBQ 350g", "qty": 1, "notes": "Salsa BBQ aparte"},
                {"product": "Papas Fritas con Cheddar", "qty": 1, "modifiers": ["Huevo Frito"]},
                {"product": "Cerveza Club Colombia 330ml", "qty": 2},
            ],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(minutes=22),
            customer_notes="Mesa 4",
            payment_method=PaymentMethod.CARD,
            tx_ref="CARD-9004",
        )

        # 5. Hoy hace 12m - confirmada (Daviplata)
        today_transfer += await self._create_order_with_items(
            company_id=company_id,
            branch_id=main_branch.id,
            cashier_id=cashier.id,
            order_number="ORD-0005",
            status=OrderStatus.CONFIRMED,
            delivery_type="delivery",
            lines=[
                {"product": "Perro Caliente Premium", "qty": 2, "modifiers": ["Salsa de la Casa Extra"]},
                {"product": "Coca-Cola 400ml", "qty": 2},
            ],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(minutes=12),
            customer=cust2,
            delivery_address="Calle 108 # 19-15, Torre 2 Apto 801",
            delivery_fee=Decimal("5000.00"),
            delivery_person_id=delivery_user.id if delivery_user else None,
            payment_method=PaymentMethod.DAVIPLATA,
            tx_ref="DAVI-9005",
        )

        # 6. Hoy hace 5m - pendiente de pago / confirmación
        await self._create_order_with_items(
            company_id=company_id,
            branch_id=main_branch.id,
            cashier_id=cashier.id,
            order_number="ORD-0006",
            status=OrderStatus.PENDING,
            delivery_type="dine_in",
            lines=[
                {"product": "Hamburguesa Artesanal Doble", "qty": 1, "modifiers": ["Tocineta Crispy"]},
                {"product": "Salchipapa Especial FastOps", "qty": 1},
            ],
            product_map=product_map,
            modifier_map=modifier_map,
            created_at=now - timedelta(minutes=5),
            customer=cust3,
            customer_notes="Mesa 7 - Sin cebolla",
            payment_method=None,
        )

        # Actualizar contador de órdenes de la sucursal principal
        self.session.add(
            OrderCounter(
                company_id=company_id,
                branch_id=main_branch.id,
                counter_type="general",
                prefix="ORD-",
                last_value=6,
            )
        )

        # Abrir turno de caja activo para MAIN
        initial_cash = Decimal("200000.00")
        expected_total = initial_cash + today_cash + today_card + today_transfer
        self.session.add(
            CashClosure(
                company_id=company_id,
                branch_id=main_branch.id,
                user_id=cashier.id,
                opened_at=now - timedelta(hours=6),
                initial_cash=initial_cash,
                expected_cash=today_cash,
                expected_card=today_card,
                expected_transfer=today_transfer,
                expected_total=expected_total,
                status=CashClosureStatus.OPEN,
                notes="Turno de prueba inicializado por master_seed.py",
            )
        )

        await self.session.commit()
        print(
            f"  Órdenes fastops creadas: 6 | Caja abierta MAIN (esperado total COP {expected_total:,.0f})"
        )

    async def _seed_autospa_operations(
        self,
        company_id: int,
        branch_map: Dict[str, Any],
        user_map: Dict[str, Any],
        product_map: Dict[str, Any],
        customer_map: Dict[str, Any],
    ) -> None:
        from sqlmodel import select
        from app.models import Order, OrderCounter, OrderStatus, PaymentMethod

        existing_order = await self.session.execute(
            select(Order).where(Order.company_id == company_id).limit(1)
        )
        if existing_order.scalar_one_or_none():
            print("  Órdenes demo autospa ya existen; se omite duplicación.")
            return

        sede1 = branch_map["SEDE1"]
        cashier = user_map.get("operario1") or user_map["admin"]
        cust1 = customer_map.get("3152223344")
        cust2 = customer_map.get("3185556677")
        now = datetime.utcnow()

        await self._create_order_with_items(
            company_id=company_id,
            branch_id=sede1.id,
            cashier_id=cashier.id,
            order_number="WASH-0001",
            status=OrderStatus.DELIVERED,
            delivery_type="dine_in",
            lines=[{"product": "Lavado General Camioneta / SUV", "qty": 1}],
            product_map=product_map,
            modifier_map={},
            created_at=now - timedelta(hours=4),
            customer=cust1,
            customer_notes="Placa ABC123 - Bahía 1",
            payment_method=PaymentMethod.NEQUI,
            tx_ref="WASH-N-001",
        )
        await self._create_order_with_items(
            company_id=company_id,
            branch_id=sede1.id,
            cashier_id=cashier.id,
            order_number="WASH-0002",
            status=OrderStatus.PREPARING,
            delivery_type="dine_in",
            lines=[{"product": "Polichado y Encerado Express", "qty": 1}],
            product_map=product_map,
            modifier_map={},
            created_at=now - timedelta(minutes=30),
            customer=cust2,
            customer_notes="Placa XYZ789 - Bahía 2",
            payment_method=PaymentMethod.CARD,
            tx_ref="WASH-C-002",
        )
        self.session.add(
            OrderCounter(
                company_id=company_id,
                branch_id=sede1.id,
                counter_type="general",
                prefix="WASH-",
                last_value=2,
            )
        )
        await self.session.commit()
        print("  Órdenes autospa creadas: 2")


async def run_async(company_filter: str, reset: bool) -> None:
    from app.database import async_session

    async with async_session() as session:
        seeder = MasterSeeder(session, company_filter=company_filter)
        await seeder.run(reset=reset)


def main() -> None:
    parser = argparse.ArgumentParser(description="Master Seed Script para FastOps SaaS")
    parser.add_argument("--dry-run", action="store_true", help="Mostrar resumen sin tocar la BD")
    parser.add_argument("--reset", action="store_true", help="Limpiar todas las tablas antes de poblar")
    parser.add_argument(
        "--company",
        default="all",
        help="Slug de compañía específica (fastops, autospa) o 'all' (default)",
    )
    args = parser.parse_args()

    if args.dry_run:
        print_dry_run_summary(args.company)
        return

    asyncio.run(run_async(company_filter=args.company, reset=args.reset))


if __name__ == "__main__":
    main()
