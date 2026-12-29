"""
Suite de regresión P1: Operaciones reales (GET /orders, reembolsos) y Arquitectura Modular Multi-Vertical
(ModuleRegistry, /config/modules, EventBus, Workflows configurables).
"""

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
from app.models.order import Order, OrderStatus
from app.models.payment import Payment, PaymentMethod, PaymentStatus
from app.utils.security import create_access_token, get_password_hash
from app.core.events import EventBus
from app.core.workflows import get_workflow


async def _seed_p1_tenants(session: AsyncSession):
    comp_a = Company(name="Restaurante Alpha", slug=f"alpha-{uuid.uuid4().hex[:6]}", is_active=True)
    comp_b = Company(name="Empresa Beta", slug=f"beta-{uuid.uuid4().hex[:6]}", is_active=True)
    session.add_all([comp_a, comp_b])
    await session.flush()

    branch_a = Branch(company_id=comp_a.id, name="Principal A", code="MAIN", is_main=True, is_active=True)
    branch_b = Branch(company_id=comp_b.id, name="Principal B", code="MAIN", is_main=True, is_active=True)
    session.add_all([branch_a, branch_b])
    await session.flush()

    cat = PermissionCategory(code=f"p1_{uuid.uuid4().hex[:6]}", name="P1", icon="star", color="#000")
    session.add(cat)
    await session.flush()

    codes = ["orders.read", "orders.cancel", "orders.update", "settings.update", "settings.read"]
    perms = {}
    for code in codes:
        existing = (
            await session.execute(select(Permission).where(Permission.code == code, Permission.company_id == None))
        ).scalar_one_or_none()
        if not existing:
            resource, action = code.split(".", 1)
            existing = Permission(
                category_id=cat.id,
                code=code,
                name=code,
                resource=resource,
                action=action,
                company_id=None,
                is_system=True,
            )
            session.add(existing)
            await session.flush()
        perms[code] = existing

    role_a = Role(company_id=comp_a.id, name="Admin", code="admin", hierarchy_level=100, is_system=True)
    role_b = Role(company_id=comp_b.id, name="Admin", code="admin", hierarchy_level=100, is_system=True)
    session.add_all([role_a, role_b])
    await session.flush()

    for code in codes:
        session.add(RolePermission(role_id=role_a.id, permission_id=perms[code].id))
        session.add(RolePermission(role_id=role_b.id, permission_id=perms[code].id))

    pw = get_password_hash("Pass123!")
    user_a = User(company_id=comp_a.id, branch_id=branch_a.id, role_id=role_a.id, username="adm_a", email="aa@test.com", hashed_password=pw, role="admin", is_active=True)
    user_b = User(company_id=comp_b.id, branch_id=branch_b.id, role_id=role_b.id, username="adm_b", email="bb@test.com", hashed_password=pw, role="admin", is_active=True)
    session.add_all([user_a, user_b])
    await session.commit()

    def tok(u: User):
        return create_access_token(
            data={"sub": str(u.id), "user_id": u.id, "company_id": u.company_id, "branch_id": u.branch_id, "role": "admin", "plan": "free"},
            role_code="admin",
        )

    return {
        "comp_a": comp_a, "comp_b": comp_b,
        "branch_a": branch_a, "branch_b": branch_b,
        "user_a": user_a, "user_b": user_b,
        "token_a": tok(user_a), "token_b": tok(user_b),
    }


@pytest.mark.asyncio
async def test_orders_list_pagination_filter_and_tenant_isolation(client: AsyncClient, session: AsyncSession):
    ctx = await _seed_p1_tenants(session)
    o1 = Order(company_id=ctx["comp_a"].id, branch_id=ctx["branch_a"].id, order_number="M-00001", status=OrderStatus.PENDING, delivery_type="dine_in", subtotal=Decimal("10000"), tax_total=Decimal("0"), total=Decimal("10000"))
    o2 = Order(company_id=ctx["comp_a"].id, branch_id=ctx["branch_a"].id, order_number="D-00001", status=OrderStatus.READY, delivery_type="delivery", subtotal=Decimal("20000"), tax_total=Decimal("0"), total=Decimal("20000"))
    o_b = Order(company_id=ctx["comp_b"].id, branch_id=ctx["branch_b"].id, order_number="M-00099", status=OrderStatus.PENDING, delivery_type="dine_in", subtotal=Decimal("5000"), tax_total=Decimal("0"), total=Decimal("5000"))
    session.add_all([o1, o2, o_b])
    await session.commit()

    headers_a = {"Authorization": f"Bearer {ctx['token_a']}"}
    res = await client.get("/orders/?page=1&page_size=10", headers=headers_a)
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 2
    assert all(item["company_id"] == ctx["comp_a"].id for item in data["items"])

    res_del = await client.get("/orders/?delivery_type=delivery&status=ready", headers=headers_a)
    assert res_del.status_code == 200
    assert res_del.json()["total"] == 1
    assert res_del.json()["items"][0]["order_number"] == "D-00001"


@pytest.mark.asyncio
async def test_payment_refund_and_idor_protection(client: AsyncClient, session: AsyncSession):
    ctx = await _seed_p1_tenants(session)
    order = Order(company_id=ctx["comp_a"].id, branch_id=ctx["branch_a"].id, order_number="M-00010", status=OrderStatus.CONFIRMED, delivery_type="dine_in", subtotal=Decimal("15000"), tax_total=Decimal("0"), total=Decimal("15000"))
    session.add(order)
    await session.flush()

    payment = Payment(
        company_id=ctx["comp_a"].id,
        branch_id=ctx["branch_a"].id,
        user_id=ctx["user_a"].id,
        order_id=order.id,
        amount=Decimal("15000"),
        method=PaymentMethod.CASH,
        status=PaymentStatus.COMPLETED,
    )
    session.add(payment)
    await session.commit()

    headers_a = {"Authorization": f"Bearer {ctx['token_a']}"}
    headers_b = {"Authorization": f"Bearer {ctx['token_b']}"}

    # Cross-tenant -> 404
    assert (await client.post(f"/payments/{payment.id}/refund", json={"reason": "hack"}, headers=headers_b)).status_code == 404

    # Reembolso legítimo -> 200 + REFUNDED
    res_ok = await client.post(f"/payments/{payment.id}/refund", json={"reason": "Cliente canceló"}, headers=headers_a)
    assert res_ok.status_code == 200
    assert res_ok.json()["status"] == "refunded"

    # Segundo reembolso -> 400
    res_dup = await client.post(f"/payments/{payment.id}/refund", json={"reason": "Duplicado"}, headers=headers_a)
    assert res_dup.status_code == 400


@pytest.mark.asyncio
async def test_company_modules_config_and_carwash_vertical(client: AsyncClient, session: AsyncSession):
    ctx = await _seed_p1_tenants(session)
    headers_a = {"Authorization": f"Bearer {ctx['token_a']}"}

    # Por defecto: restaurante
    res_get = await client.get("/config/modules", headers=headers_a)
    assert res_get.status_code == 200
    body = res_get.json()
    assert body["business_type"] == "restaurant"
    assert "core" in body["enabled_modules"]
    assert "restaurant_kitchen" in body["enabled_modules"]

    # Cambiar a lavadero de carros con lista parcial (debe incluir 'core' y dependencias automáticamente)
    res_put = await client.put(
        "/config/modules",
        json={"business_type": "carwash", "enabled_modules": ["carwash_vehicles", "carwash_bays"]},
        headers=headers_a,
    )
    assert res_put.status_code == 200
    updated = res_put.json()
    assert updated["business_type"] == "carwash"
    assert "core" in updated["enabled_modules"]
    assert "pos" in updated["enabled_modules"]
    assert "carwash_vehicles" in updated["enabled_modules"]
    assert "carwash_bays" in updated["enabled_modules"]
    assert updated["workflow"]["status_labels"]["preparing"] == "En Lavado / Bahía"


@pytest.mark.asyncio
async def test_event_bus_and_workflows():
    bus = EventBus()
    received = []

    async def bad_handler(_payload):
        raise RuntimeError("boom")

    async def good_handler(payload):
        received.append(payload["id"])

    bus.subscribe("order.created", bad_handler)
    bus.subscribe("order.created", good_handler)

    # No debe lanzar excepción aunque bad_handler falle
    await bus.publish("order.created", {"id": 42})
    assert received == [42]

    wf_rest = get_workflow("restaurant")
    wf_wash = get_workflow("carwash")
    assert wf_rest.status_labels["preparing"] == "En Preparación"
    assert wf_wash.status_labels["preparing"] == "En Lavado / Bahía"
