"""
Suite de integración P2:
1. Separación operativa: negocios SIN inventario (`food_express`, ej. Cholados) vs CON inventario (`restaurant`).
2. Pagos en línea con Wompi Colombia: firma SHA-256 de integridad, validación criptográfica de Webhook y rechazo de firmas falsas.
3. CRM, Fidelización y Promociones: segmentación RFM, cupones por segmento, descuentos proporcionales y acumulación de puntos.
"""

import time
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.modules import VERTICAL_PRESETS
from app.models.branch import Branch
from app.models.category import Category
from app.models.company import Company
from app.models.customer import Customer
from app.models.modifier import ProductModifier
from app.models.order import Order, OrderStatus
from app.models.payment import PaymentMethod, PaymentStatus
from app.models.permission import Permission
from app.models.permission_category import PermissionCategory
from app.models.product import Product
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.user import User
from app.services.wompi_service import WompiService
from app.utils.security import create_access_token, get_password_hash


async def _bootstrap_company(
    session: AsyncSession,
    *,
    name: str,
    business_type: str,
    enabled_modules: list[str],
    payment_config: dict | None = None,
):
    comp = Company(
        name=name,
        slug=f"{business_type}-{uuid.uuid4().hex[:6]}",
        business_type=business_type,
        enabled_modules=enabled_modules,
        payment_config=payment_config,
        is_active=True,
    )
    session.add(comp)
    await session.flush()

    branch = Branch(
        company_id=comp.id,
        name="Sede Principal",
        code="MAIN",
        is_main=True,
        is_active=True,
    )
    session.add(branch)
    await session.flush()

    pcat = PermissionCategory(
        code=f"p2_{uuid.uuid4().hex[:6]}", name="P2", icon="star", color="#FF6B00"
    )
    session.add(pcat)
    await session.flush()

    perm_codes = [
        "orders.create",
        "orders.read",
        "orders.update",
        "orders.cancel",
        "products.read",
        "products.create",
        "products.update",
        "customers.read",
        "customers.create",
        "settings.read",
        "settings.update",
    ]
    perms = {}
    for code in perm_codes:
        existing = (
            await session.execute(
                select(Permission).where(Permission.code == code, Permission.company_id == None)
            )
        ).scalar_one_or_none()
        if not existing:
            res_part, act_part = code.split(".", 1)
            existing = Permission(
                category_id=pcat.id,
                code=code,
                name=code,
                resource=res_part,
                action=act_part,
                company_id=None,
                is_system=True,
            )
            session.add(existing)
            await session.flush()
        perms[code] = existing

    role = Role(
        company_id=comp.id,
        name="Admin",
        code="admin",
        hierarchy_level=100,
        is_system=True,
    )
    session.add(role)
    await session.flush()

    for code in perm_codes:
        session.add(RolePermission(role_id=role.id, permission_id=perms[code].id))

    user = User(
        company_id=comp.id,
        branch_id=branch.id,
        role_id=role.id,
        username=f"adm_{uuid.uuid4().hex[:5]}",
        email="admin@test.co",
        hashed_password=get_password_hash("Secret123!"),
        role="admin",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    cat = Category(company_id=comp.id, name="Cholados", is_active=True)
    session.add(cat)
    await session.flush()

    prod = Product(
        company_id=comp.id,
        category_id=cat.id,
        name="Cholado Supremo",
        price=Decimal("16000.00"),
        tax_rate=Decimal("0.00"),
        is_active=True,
    )
    mod = ProductModifier(
        company_id=comp.id,
        name="Bola de Helado Extra",
        extra_price=Decimal("4000.00"),
        is_active=True,
    )
    session.add_all([prod, mod])
    await session.commit()

    token = create_access_token(
        data={
            "sub": str(user.id),
            "user_id": user.id,
            "company_id": comp.id,
            "branch_id": branch.id,
            "role": "admin",
            "plan": "basic",
        },
        role_code="admin",
    )
    return {
        "company": comp,
        "branch": branch,
        "user": user,
        "product": prod,
        "modifier": mod,
        "headers": {"Authorization": f"Bearer {token}"},
    }


@pytest.mark.asyncio
async def test_food_express_sells_and_cancels_without_inventory_while_restaurant_enforces_stock(
    client: AsyncClient, session: AsyncSession
):
    # 1. Negocio SIN inventario (Choladería - food_express)
    cholados = await _bootstrap_company(
        session,
        name="Cholados El Parque",
        business_type="food_express",
        enabled_modules=VERTICAL_PRESETS["food_express"],
    )

    order_payload = {
        "branch_id": cholados["branch"].id,
        "delivery_type": "takeaway",
        "items": [
            {
                "product_id": cholados["product"].id,
                "quantity": 2,
                "modifiers": [cholados["modifier"].id],
            }
        ],
        "payments": [{"amount": 40000, "method": "cash"}],
    }
    res_ok = await client.post("/orders/", json=order_payload, headers=cholados["headers"])
    assert res_ok.status_code in (200, 201), res_ok.text
    created = res_ok.json()
    assert Decimal(str(created["total"])) == Decimal("40000.00")
    assert created["status"] == "confirmed"

    # Cancelación limpia sin errores de inventario
    res_cancel = await client.patch(
        f"/orders/{created['id']}/status",
        json={"status": "cancelled"},
        headers=cholados["headers"],
    )
    assert res_cancel.status_code == 200
    assert res_cancel.json()["status"] == "cancelled"

    # 2. Negocio CON inventario (`restaurant`) sin stock cargado debe bloquear la venta
    full_rest = await _bootstrap_company(
        session,
        name="Restaurante Con Stock",
        business_type="restaurant",
        enabled_modules=VERTICAL_PRESETS["restaurant"],
    )
    bad_payload = {
        "branch_id": full_rest["branch"].id,
        "delivery_type": "dine_in",
        "items": [{"product_id": full_rest["product"].id, "quantity": 1}],
    }
    res_stock_err = await client.post("/orders/", json=bad_payload, headers=full_rest["headers"])
    assert res_stock_err.status_code == 400
    assert "Stock insuficiente" in res_stock_err.json()["detail"]


@pytest.mark.asyncio
async def test_wompi_checkout_signature_and_webhook_verification(
    client: AsyncClient, session: AsyncSession
):
    integrity_secret = "test_integrity_secret_cholados_123"
    events_secret = "test_events_secret_cholados_456"

    ctx = await _bootstrap_company(
        session,
        name="Cholados Wompi",
        business_type="food_express",
        enabled_modules=VERTICAL_PRESETS["food_express"],
        payment_config={
            "wompi_enabled": True,
            "wompi_environment": "sandbox",
            "wompi_public_key": "pub_test_cholados_abc",
            "wompi_integrity_secret": integrity_secret,
            "wompi_events_secret": events_secret,
        },
    )
    cust = Customer(
        company_id=ctx["company"].id,
        phone="3009998877",
        full_name="Cliente Wompi",
        loyalty_points=0,
    )
    session.add(cust)
    await session.commit()

    # 1. Crear orden pendiente de pago ($20.000 COP)
    ord_res = await client.post(
        "/orders/",
        json={
            "branch_id": ctx["branch"].id,
            "customer_id": cust.id,
            "delivery_type": "dine_in",
            "items": [
                {
                    "product_id": ctx["product"].id,
                    "quantity": 1,
                    "modifiers": [ctx["modifier"].id],
                }
            ],
        },
        headers=ctx["headers"],
    )
    assert ord_res.status_code in (200, 201)
    order_id = ord_res.json()["id"]
    assert ord_res.json()["status"] == "pending"

    # 2. Generar sesión de Web Checkout Wompi y verificar firma SHA-256 oficial
    chk_res = await client.post(
        "/payments/wompi/checkout",
        json={"order_id": order_id},
        headers=ctx["headers"],
    )
    assert chk_res.status_code == 200, chk_res.text
    chk = chk_res.json()
    assert chk["amount_in_cents"] == 2000000
    expected_sig = WompiService.compute_integrity_signature(
        chk["reference"], 2000000, "COP", integrity_secret
    )
    assert chk["signature_integrity"] == expected_sig
    assert "checkout.wompi.co/p/" in chk["checkout_url"]

    # 3. Webhook con checksum FALSO debe ser rechazado con 401
    ts = int(time.time())
    tx_data = {
        "transaction": {
            "id": "wompi-tx-999",
            "reference": chk["reference"],
            "status": "APPROVED",
            "amount_in_cents": 2000000,
            "currency": "COP",
        }
    }
    props = ["transaction.id", "transaction.status", "transaction.amount_in_cents"]
    forged_event = {
        "event": "transaction.updated",
        "data": tx_data,
        "signature": {"properties": props, "checksum": "deadbeef" * 8, "timestamp": ts},
    }
    res_forged = await client.post("/payments/wompi/webhook", json=forged_event)
    assert res_forged.status_code == 401

    # 4. Webhook con checksum AUTÉNTICO aprueba pago, confirma orden y suma puntos CRM
    valid_checksum = WompiService.compute_webhook_checksum(tx_data, props, ts, events_secret)
    valid_event = {
        "event": "transaction.updated",
        "data": tx_data,
        "signature": {"properties": props, "checksum": valid_checksum, "timestamp": ts},
    }
    res_valid = await client.post(
        "/payments/wompi/webhook",
        json=valid_event,
        headers={"X-Event-Checksum": valid_checksum},
    )
    assert res_valid.status_code == 200
    assert res_valid.json()["payment_status"] == "completed"
    assert res_valid.json()["order_status"] == "confirmed"

    # Verificar orden confirmada y puntos acreditados (20 puntos por $20.000 COP)
    ord_after = await client.get(f"/orders/{order_id}", headers=ctx["headers"])
    assert ord_after.json()["status"] == "confirmed"

    cust_detail = await client.get(f"/crm/customers/{cust.id}", headers=ctx["headers"])
    assert cust_detail.status_code == 200
    assert cust_detail.json()["loyalty_points"] == 20


@pytest.mark.asyncio
async def test_crm_segmentation_and_targeted_promotions(
    client: AsyncClient, session: AsyncSession
):
    ctx = await _bootstrap_company(
        session,
        name="Cholados CRM",
        business_type="food_express",
        enabled_modules=VERTICAL_PRESETS["food_express"],
    )

    vip_cust = Customer(company_id=ctx["company"].id, phone="3101111111", full_name="Cliente VIP")
    new_cust = Customer(company_id=ctx["company"].id, phone="3102222222", full_name="Cliente Nuevo")
    risk_cust = Customer(company_id=ctx["company"].id, phone="3103333333", full_name="Cliente En Riesgo")
    session.add_all([vip_cust, new_cust, risk_cust])
    await session.flush()

    now = datetime.utcnow()
    # 5 compras recientes para VIP
    for i in range(5):
        session.add(
            Order(
                company_id=ctx["company"].id,
                branch_id=ctx["branch"].id,
                customer_id=vip_cust.id,
                order_number=f"V-{i}",
                status=OrderStatus.DELIVERED,
                subtotal=Decimal("40000"),
                tax_total=Decimal("0"),
                total=Decimal("40000"),
                created_at=now - timedelta(days=i + 1),
            )
        )
    # 2 compras hace >25 días para En Riesgo
    for i in range(2):
        session.add(
            Order(
                company_id=ctx["company"].id,
                branch_id=ctx["branch"].id,
                customer_id=risk_cust.id,
                order_number=f"R-{i}",
                status=OrderStatus.DELIVERED,
                subtotal=Decimal("20000"),
                tax_total=Decimal("0"),
                total=Decimal("20000"),
                created_at=now - timedelta(days=26 + i),
            )
        )
    await session.commit()

    # Crear promoción exclusiva VIP (20% OFF)
    promo_res = await client.post(
        "/crm/promotions",
        json={
            "code": "SOLOVIP20",
            "name": "20% Exclusivo VIP",
            "discount_type": "percentage",
            "discount_value": 20,
            "min_order_amount": 15000,
            "target_segment": "vip",
            "min_loyalty_orders": 5,
        },
        headers=ctx["headers"],
    )
    assert promo_res.status_code == 201

    # Cliente nuevo NO puede usar promoción VIP
    bad_val = await client.post(
        "/crm/promotions/validate",
        json={"code": "SOLOVIP20", "subtotal": 32000, "customer_id": new_cust.id},
        headers=ctx["headers"],
    )
    assert bad_val.status_code == 400

    # Cliente VIP SÍ puede usarla y aplica 20% sobre $32.000 = -$6.400 -> total $25.600
    ord_vip = await client.post(
        "/orders/",
        json={
            "branch_id": ctx["branch"].id,
            "customer_id": vip_cust.id,
            "promotion_code": "SOLOVIP20",
            "delivery_type": "dine_in",
            "items": [{"product_id": ctx["product"].id, "quantity": 2}],
            "payments": [{"amount": 25600, "method": "nequi"}],
        },
        headers=ctx["headers"],
    )
    assert ord_vip.status_code in (200, 201), ord_vip.text
    body = ord_vip.json()
    assert Decimal(str(body["discount_total"])) == Decimal("6400.00")
    assert Decimal(str(body["total"])) == Decimal("25600.00")
    assert body["discount_code"] == "SOLOVIP20"

    # Verificar analítica CRM
    analytics_res = await client.get("/crm/analytics", headers=ctx["headers"])
    assert analytics_res.status_code == 200
    analytics = analytics_res.json()
    assert analytics["segments"]["vip"] >= 1
    assert analytics["segments"]["at_risk"] >= 1
    assert len(analytics["recommendations"]) >= 1
