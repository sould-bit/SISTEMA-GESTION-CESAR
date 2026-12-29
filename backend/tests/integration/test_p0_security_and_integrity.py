"""
Suite de regresión P0: Seguridad crítica, aislamiento multi-tenant (IDOR), RBAC e integridad transaccional.
Ejecuta sobre SQLite async en memoria sin depender de Redis ni PostgreSQL de desarrollo.
"""

from datetime import datetime
from decimal import Decimal
import uuid
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.branch import Branch
from app.models.user import User
from app.models.role import Role
from app.models.permission_category import PermissionCategory
from app.models.permission import Permission
from app.models.role_permission import RolePermission
from app.models.product import Product
from app.models.ingredient import Ingredient, IngredientType
from app.models.ingredient_inventory import IngredientInventory
from app.models.ingredient_batch import IngredientBatch
from app.models.recipe import Recipe
from app.models.recipe_item import RecipeItem
from app.models.modifier import ProductModifier
from app.models.cash_closure import CashClosure, CashClosureStatus
from app.models.inventory_count import InventoryCount, InventoryCountStatus
from app.models.production_event import ProductionEvent
from app.models.order import Order, OrderStatus
from app.utils.security import create_access_token, create_refresh_token, get_password_hash
from app.services.order_service import OrderService
from app.services.order_state_machine import OrderStateMachine
from app.services.cost_engine_service import CostEngineService
from app.services.delivery_service import DeliveryService
from app.schemas.order import OrderCreate, OrderItemCreate


async def _seed_two_tenants(session: AsyncSession):
    # Empresas
    comp_a = Company(name="Empresa A", slug=f"empresa-a-{uuid.uuid4().hex[:6]}", is_active=True)
    comp_b = Company(name="Empresa B", slug=f"empresa-b-{uuid.uuid4().hex[:6]}", is_active=True)
    session.add_all([comp_a, comp_b])
    await session.flush()

    branch_a = Branch(company_id=comp_a.id, name="Sucursal A", code="MAIN", is_main=True, is_active=True)
    branch_b = Branch(company_id=comp_b.id, name="Sucursal B", code="MAIN", is_main=True, is_active=True)
    session.add_all([branch_a, branch_b])
    await session.flush()

    # Categoría y permisos globales mínimos
    cat = PermissionCategory(code=f"cat_{uuid.uuid4().hex[:6]}", name="General", icon="star", color="#000")
    session.add(cat)
    await session.flush()

    perm_codes = [
        "audit.read", "cash.open", "cash.read", "cash.close",
        "products.read", "products.create", "products.update", "products.delete",
        "inventory.read", "inventory.adjust",
        "orders.create", "orders.read", "orders.update",
        "delivery.read", "delivery.manage",
    ]
    perms = {}
    for code in perm_codes:
        res = (await session.execute(select(Permission).where(Permission.code == code, Permission.company_id == None))).scalar_one_or_none()
        if not res:
            resource, action = code.split(".", 1)
            res = Permission(category_id=cat.id, code=code, name=code, resource=resource, action=action, company_id=None, is_system=True)
            session.add(res)
            await session.flush()
        perms[code] = res

    role_admin_a = Role(company_id=comp_a.id, name="Administrador", code="admin", hierarchy_level=100, is_system=True)
    role_admin_b = Role(company_id=comp_b.id, name="Administrador", code="admin", hierarchy_level=100, is_system=True)
    role_delivery_a = Role(company_id=comp_a.id, name="Repartidor", code="delivery", hierarchy_level=20, is_system=True)
    session.add_all([role_admin_a, role_admin_b, role_delivery_a])
    await session.flush()

    for code in perm_codes:
        session.add(RolePermission(role_id=role_admin_a.id, permission_id=perms[code].id))
        session.add(RolePermission(role_id=role_admin_b.id, permission_id=perms[code].id))
    for code in ["delivery.read", "delivery.manage", "orders.read"]:
        session.add(RolePermission(role_id=role_delivery_a.id, permission_id=perms[code].id))

    pw_hash = get_password_hash("TestPass123!")
    user_a = User(company_id=comp_a.id, branch_id=branch_a.id, role_id=role_admin_a.id, username="admin_a", email="a@test.com", hashed_password=pw_hash, role="admin", is_active=True)
    user_b = User(company_id=comp_b.id, branch_id=branch_b.id, role_id=role_admin_b.id, username="admin_b", email="b@test.com", hashed_password=pw_hash, role="admin", is_active=True)
    driver_a = User(company_id=comp_a.id, branch_id=branch_a.id, role_id=role_delivery_a.id, username="driver_a", email="driver@test.com", hashed_password=pw_hash, role="delivery", is_active=True)
    session.add_all([user_a, user_b, driver_a])
    await session.commit()

    def make_token(user: User, role_code: str):
        return create_access_token(
            data={"sub": str(user.id), "user_id": user.id, "company_id": user.company_id, "branch_id": user.branch_id, "role": user.role, "plan": "free"},
            role_code=role_code,
        )

    return {
        "comp_a": comp_a, "comp_b": comp_b,
        "branch_a": branch_a, "branch_b": branch_b,
        "user_a": user_a, "user_b": user_b, "driver_a": driver_a,
        "token_a": make_token(user_a, "admin"),
        "token_b": make_token(user_b, "admin"),
        "token_driver_a": make_token(driver_a, "delivery"),
    }


@pytest.mark.asyncio
async def test_uploads_require_auth_and_block_traversal(client: AsyncClient):
    res_unauth = await client.post("/uploads/", files={"file": ("test.png", b"\x89PNG\r\n\x1a\n1234", "image/png")})
    assert res_unauth.status_code == 401

    res_trav1 = await client.get("/uploads/..%2F..%2F.env")
    assert res_trav1.status_code in (400, 404)

    res_trav2 = await client.get("/uploads/..%5C..%5C.env")
    assert res_trav2.status_code in (400, 404)


@pytest.mark.asyncio
async def test_jwt_refresh_and_customer_login_hardening(client: AsyncClient, session: AsyncSession):
    ctx = await _seed_two_tenants(session)
    user_a = ctx["user_a"]
    refresh_tok = create_refresh_token(data={"sub": str(user_a.id), "user_id": user_a.id, "company_id": user_a.company_id})

    # Refresh token NO debe servir como Bearer access token
    res_me = await client.get("/auth/me", headers={"Authorization": f"Bearer {refresh_tok}"})
    assert res_me.status_code == 401

    # /auth/refresh sí debe aceptar refresh_token en el body
    res_refresh = await client.post("/auth/refresh", json={"refresh_token": refresh_tok})
    assert res_refresh.status_code == 200
    body = res_refresh.json()
    assert body["access_token"]
    assert body["refresh_token"]

    # Login inseguro de clientes deshabilitado por defecto
    res_cust = await client.post("/customers/auth/login", json={"phone": "3001234567", "company_slug": ctx["comp_a"].slug})
    assert res_cust.status_code == 501


@pytest.mark.asyncio
async def test_idor_cross_tenant_blocked(client: AsyncClient, session: AsyncSession):
    ctx = await _seed_two_tenants(session)
    comp_a, branch_a, user_a = ctx["comp_a"], ctx["branch_a"], ctx["user_a"]
    headers_b = {"Authorization": f"Bearer {ctx['token_b']}"}

    # Recursos pertenecientes a Empresa A
    closure_a = CashClosure(company_id=comp_a.id, branch_id=branch_a.id, user_id=user_a.id, initial_cash=Decimal("10000"), status=CashClosureStatus.OPEN)
    prod_a = Product(company_id=comp_a.id, name="Coca A", price=Decimal("5000"), is_active=True)
    mod_a = ProductModifier(company_id=comp_a.id, name="Queso Extra A", extra_price=Decimal("2000"), is_active=True)
    count_a = InventoryCount(company_id=comp_a.id, branch_id=branch_a.id, user_id=user_a.id, status=InventoryCountStatus.OPEN)
    ing_a = Ingredient(company_id=comp_a.id, name="Carne A", sku=f"SKU-{uuid.uuid4().hex[:6]}", base_unit="kg", current_cost=Decimal("20000"), ingredient_type=IngredientType.RAW)
    session.add_all([closure_a, prod_a, mod_a, count_a, ing_a])
    await session.flush()

    batch_a = IngredientBatch(ingredient_id=ing_a.id, branch_id=branch_a.id, quantity_initial=Decimal("10"), quantity_remaining=Decimal("10"), cost_per_unit=Decimal("20000"), total_cost=Decimal("200000"), is_active=True)
    session.add(batch_a)
    await session.flush()

    event_a = ProductionEvent(company_id=comp_a.id, output_ingredient_id=ing_a.id, output_batch_id=batch_a.id, output_quantity=10.0, user_id=user_a.id)
    session.add(event_a)
    await session.commit()

    # Empresa B intenta acceder/modificar recursos de Empresa A -> todos deben fallar (403/404)
    assert (await client.post(f"/cash/{closure_a.id}/close", json={"real_cash": 10000, "real_card": 0, "real_transfer": 0}, headers=headers_b)).status_code in (403, 404)
    assert (await client.put(f"/products/beverage/{prod_a.id}", json={"name": "Hack"}, headers=headers_b)).status_code in (403, 404)
    assert (await client.delete(f"/products/beverage/{prod_a.id}", headers=headers_b)).status_code in (403, 404)
    assert (await client.put(f"/modifiers/{mod_a.id}", json={"name": "Hack"}, headers=headers_b)).status_code in (403, 404)
    assert (await client.post(f"/inventory-counts/{count_a.id}/close", headers=headers_b)).status_code in (403, 404)
    assert (await client.get(f"/kitchen/production/batch/{batch_a.id}", headers=headers_b)).status_code in (403, 404)


@pytest.mark.asyncio
async def test_rbac_denies_unauthorized_role(client: AsyncClient, session: AsyncSession):
    ctx = await _seed_two_tenants(session)
    headers_driver = {"Authorization": f"Bearer {ctx['token_driver_a']}"}

    assert (await client.get("/audit/logs", headers=headers_driver)).status_code == 403
    assert (await client.post("/ingredients/", json={"name": "Sal", "base_unit": "kg", "current_cost": 1000}, headers=headers_driver)).status_code == 403


@pytest.mark.asyncio
async def test_order_integrity_duplicates_units_rollback_cancel_and_cost_engine(session: AsyncSession):
    ctx = await _seed_two_tenants(session)
    comp_a, branch_a, user_a = ctx["comp_a"], ctx["branch_a"], ctx["user_a"]

    # Ingrediente: Carne en kg a $20,000/kg, yield_factor 0.8 (20% merma)
    meat = Ingredient(
        company_id=comp_a.id,
        name="Carne Res",
        sku=f"MEAT-{uuid.uuid4().hex[:6]}",
        base_unit="kg",
        current_cost=Decimal("20000"),
        yield_factor=0.8,
        ingredient_type=IngredientType.RAW,
    )
    cheese = Ingredient(
        company_id=comp_a.id,
        name="Queso",
        sku=f"CHS-{uuid.uuid4().hex[:6]}",
        base_unit="und",
        current_cost=Decimal("1000"),
        yield_factor=1.0,
        ingredient_type=IngredientType.RAW,
    )
    burger = Product(company_id=comp_a.id, name="Burger", price=Decimal("15000"), tax_rate=Decimal("0"), is_active=True)
    extra_item = Product(company_id=comp_a.id, name="Cheesecake", price=Decimal("10000"), tax_rate=Decimal("0"), is_active=True)
    session.add_all([meat, cheese, burger, extra_item])
    await session.flush()

    # Stock inicial: 1.0 kg carne (1 lote), 0 und queso (para probar rollback)
    meat_inv = IngredientInventory(branch_id=branch_a.id, ingredient_id=meat.id, stock=Decimal("1.000"))
    meat_batch = IngredientBatch(ingredient_id=meat.id, branch_id=branch_a.id, quantity_initial=Decimal("1.0"), quantity_remaining=Decimal("1.0"), cost_per_unit=Decimal("20000"), total_cost=Decimal("20000"), is_active=True)
    cheese_inv = IngredientInventory(branch_id=branch_a.id, ingredient_id=cheese.id, stock=Decimal("0.000"))

    recipe_burger = Recipe(company_id=comp_a.id, product_id=burger.id, name="Receta Burger", is_active=True)
    recipe_extra = Recipe(company_id=comp_a.id, product_id=extra_item.id, name="Receta Cheesecake", is_active=True)
    session.add_all([meat_inv, meat_batch, cheese_inv, recipe_burger, recipe_extra])
    await session.flush()

    burger.active_recipe_id = recipe_burger.id
    extra_item.active_recipe_id = recipe_extra.id
    ri_meat = RecipeItem(recipe_id=recipe_burger.id, ingredient_id=meat.id, company_id=comp_a.id, gross_quantity=Decimal("200"), measure_unit="g")
    ri_cheese = RecipeItem(recipe_id=recipe_extra.id, ingredient_id=cheese.id, company_id=comp_a.id, gross_quantity=Decimal("1"), measure_unit="und")
    session.add_all([ri_meat, ri_cheese])
    await session.commit()

    # 1. CostEngineService: 200 g de ingrediente a $20,000/kg => $4,000 (NO $3,200 ni $4,000,000)
    cost_engine = CostEngineService(session)
    await cost_engine.recalculate_all_recipes_for_ingredient(meat.id)
    await session.refresh(ri_meat)
    assert Decimal(str(ri_meat.calculated_cost)) == Decimal("4000.00")

    # 2. OrderService: dos líneas del mismo product_id + delivery_fee=5000
    order_svc = OrderService(session)
    order_data = OrderCreate(
        branch_id=branch_a.id,
        delivery_type="delivery",
        delivery_fee=Decimal("5000"),
        items=[
            OrderItemCreate(product_id=burger.id, quantity=Decimal("1"), notes="Sin cebolla"),
            OrderItemCreate(product_id=burger.id, quantity=Decimal("1"), notes="Bien cocida"),
        ],
    )
    created = await order_svc.create_order(order_data, comp_a.id, user_a.id)
    assert len(created.items) == 2
    assert created.subtotal == Decimal("30000.00")
    assert created.delivery_fee == Decimal("5000.00")
    assert created.total == Decimal("35000.00")

    # Conversión de unidades: 2 * 200 g = 0.4 kg descontados => queda 0.6 kg
    await session.refresh(meat_inv)
    assert meat_inv.stock == Decimal("0.600")

    # 3. Cancelación restaura el stock descontado (0.6 + 0.4 = 1.0 kg)
    order_orm = await session.get(Order, created.id)
    machine = OrderStateMachine(session)
    await machine.transition(order_orm, OrderStatus.CANCELLED, user=user_a)
    await session.refresh(meat_inv)
    assert meat_inv.stock == Decimal("1.000")

    # 4. Atomicidad: 1er item tiene stock (burger), 2do item NO tiene stock (cheesecake) -> rollback total
    failing_order = OrderCreate(
        branch_id=branch_a.id,
        items=[
            OrderItemCreate(product_id=burger.id, quantity=Decimal("1")),
            OrderItemCreate(product_id=extra_item.id, quantity=Decimal("1")),
        ],
    )
    with pytest.raises(Exception):
        await order_svc.create_order(failing_order, comp_a.id, user_a.id)
    await session.refresh(meat_inv)
    assert meat_inv.stock == Decimal("1.000")

    # 5. DeliveryService.get_available_drivers no falla y encuentra al repartidor
    delivery_svc = DeliveryService(session)
    drivers = await delivery_svc.get_available_drivers(comp_a.id)
    assert any(d.username == "driver_a" for d in drivers)
