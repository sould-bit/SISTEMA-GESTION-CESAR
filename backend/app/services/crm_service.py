"""
CRM, Fidelización, Segmentación RFM y Motor de Promociones Multi-Tenant.
Permite retener clientes recurrentes y tomar decisiones basadas en datos reales de compra.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.customer import Customer
from app.models.order import Order, OrderItem, OrderStatus
from app.models.product import Product
from app.models.promotion import Promotion


SEGMENT_LABELS: Dict[str, str] = {
    "vip": "VIP",
    "recurrent": "Recurrente",
    "new": "Nuevo",
    "at_risk": "En Riesgo",
    "inactive": "Inactivo",
}


def classify_customer_segment(
    orders_count: int,
    total_spent: Decimal,
    days_since_last_order: Optional[int],
    days_since_registered: int = 0,
) -> str:
    """Clasificación RFM pragmática para negocios gastronómicos y de servicios."""
    if orders_count <= 0:
        return "new" if days_since_registered <= 15 else "inactive"

    days = days_since_last_order if days_since_last_order is not None else 0

    if days > 45:
        return "inactive"
    if orders_count >= 2 and days > 21:
        return "at_risk"
    if (orders_count >= 5 or total_spent >= Decimal("180000")) and days <= 30:
        return "vip"
    if orders_count >= 2:
        return "recurrent"
    return "new" if days <= 30 else "inactive"


class CrmService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_customer_metrics_map(self, company_id: int) -> Dict[int, Dict[str, Any]]:
        """Calcula métricas reales por cliente en una sola consulta agregada + producto favorito."""
        now = datetime.utcnow()
        stmt = (
            select(
                Order.customer_id,
                func.count(Order.id).label("orders_count"),
                func.coalesce(func.sum(Order.total), 0).label("total_spent"),
                func.max(Order.created_at).label("last_order_at"),
            )
            .where(
                Order.company_id == company_id,
                Order.customer_id.is_not(None),
                Order.status != OrderStatus.CANCELLED,
            )
            .group_by(Order.customer_id)
        )
        rows = (await self.db.execute(stmt)).all()

        # Producto favorito por cliente
        fav_stmt = (
            select(
                Order.customer_id,
                Product.name,
                func.sum(OrderItem.quantity).label("qty"),
            )
            .join(OrderItem, OrderItem.order_id == Order.id)
            .join(Product, Product.id == OrderItem.product_id)
            .where(
                Order.company_id == company_id,
                Order.customer_id.is_not(None),
                Order.status != OrderStatus.CANCELLED,
            )
            .group_by(Order.customer_id, Product.name)
            .order_by(Order.customer_id, desc("qty"))
        )
        fav_rows = (await self.db.execute(fav_stmt)).all()
        fav_by_customer: Dict[int, str] = {}
        for cid, pname, _qty in fav_rows:
            if cid not in fav_by_customer:
                fav_by_customer[cid] = pname

        metrics: Dict[int, Dict[str, Any]] = {}
        for cid, count, spent, last_at in rows:
            spent_dec = Decimal(str(spent or 0)).quantize(Decimal("0.01"))
            cnt = int(count or 0)
            avg = (spent_dec / Decimal(cnt)).quantize(Decimal("0.01")) if cnt > 0 else Decimal("0.00")
            days_since = (now - last_at).days if last_at else None
            metrics[cid] = {
                "orders_count": cnt,
                "total_spent": spent_dec,
                "average_ticket": avg,
                "last_order_at": last_at,
                "days_since_last_order": days_since,
                "favorite_product": fav_by_customer.get(cid),
            }
        return metrics

    async def list_customers_enriched(
        self,
        company_id: int,
        segment: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        now = datetime.utcnow()
        stmt = (
            select(Customer)
            .where(Customer.company_id == company_id, Customer.is_active == True)
            .options(selectinload(Customer.addresses))
            .order_by(Customer.created_at.desc())
        )
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                (Customer.full_name.ilike(pattern)) | (Customer.phone.ilike(pattern))
            )

        customers = (await self.db.execute(stmt.limit(limit * 2))).scalars().all()
        metrics_map = await self.get_customer_metrics_map(company_id)

        enriched: List[Dict[str, Any]] = []
        for cust in customers:
            m = metrics_map.get(
                cust.id,
                {
                    "orders_count": 0,
                    "total_spent": Decimal("0.00"),
                    "average_ticket": Decimal("0.00"),
                    "last_order_at": None,
                    "days_since_last_order": None,
                    "favorite_product": None,
                },
            )
            reg_days = (now - cust.created_at).days if cust.created_at else 0
            seg = classify_customer_segment(
                m["orders_count"],
                m["total_spent"],
                m["days_since_last_order"],
                reg_days,
            )
            if segment and segment != "all" and seg != segment:
                continue

            enriched.append(
                {
                    "id": cust.id,
                    "phone": cust.phone,
                    "full_name": cust.full_name,
                    "email": cust.email,
                    "notes": cust.notes,
                    "tags": cust.tags,
                    "loyalty_points": cust.loyalty_points or 0,
                    "created_at": cust.created_at,
                    "segment": seg,
                    "segment_label": SEGMENT_LABELS.get(seg, seg),
                    "orders_count": m["orders_count"],
                    "total_spent": float(m["total_spent"]),
                    "average_ticket": float(m["average_ticket"]),
                    "last_order_at": m["last_order_at"],
                    "days_since_last_order": m["days_since_last_order"],
                    "favorite_product": m["favorite_product"],
                    "addresses": [
                        {
                            "id": a.id,
                            "name": a.name,
                            "address": a.address,
                            "details": a.details,
                            "is_default": a.is_default,
                        }
                        for a in (cust.addresses or [])
                    ],
                }
            )

        enriched.sort(key=lambda x: (x["total_spent"], x["orders_count"]), reverse=True)
        return enriched[:limit]

    async def get_customer_detail(self, company_id: int, customer_id: int) -> Dict[str, Any]:
        stmt = (
            select(Customer)
            .where(Customer.id == customer_id, Customer.company_id == company_id)
            .options(selectinload(Customer.addresses))
        )
        cust = (await self.db.execute(stmt)).scalar_one_or_none()
        if not cust:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

        metrics_map = await self.get_customer_metrics_map(company_id)
        m = metrics_map.get(
            cust.id,
            {
                "orders_count": 0,
                "total_spent": Decimal("0.00"),
                "average_ticket": Decimal("0.00"),
                "last_order_at": None,
                "days_since_last_order": None,
                "favorite_product": None,
            },
        )
        reg_days = (datetime.utcnow() - cust.created_at).days if cust.created_at else 0
        seg = classify_customer_segment(
            m["orders_count"], m["total_spent"], m["days_since_last_order"], reg_days
        )

        orders_stmt = (
            select(Order)
            .where(Order.company_id == company_id, Order.customer_id == cust.id)
            .order_by(Order.created_at.desc())
            .limit(15)
        )
        recent_orders = (await self.db.execute(orders_stmt)).scalars().all()

        return {
            "id": cust.id,
            "phone": cust.phone,
            "full_name": cust.full_name,
            "email": cust.email,
            "notes": cust.notes,
            "tags": cust.tags,
            "loyalty_points": cust.loyalty_points or 0,
            "segment": seg,
            "segment_label": SEGMENT_LABELS.get(seg, seg),
            "orders_count": m["orders_count"],
            "total_spent": float(m["total_spent"]),
            "average_ticket": float(m["average_ticket"]),
            "last_order_at": m["last_order_at"],
            "days_since_last_order": m["days_since_last_order"],
            "favorite_product": m["favorite_product"],
            "addresses": [
                {
                    "id": a.id,
                    "name": a.name,
                    "address": a.address,
                    "details": a.details,
                    "is_default": a.is_default,
                }
                for a in (cust.addresses or [])
            ],
            "recent_orders": [
                {
                    "id": o.id,
                    "order_number": o.order_number,
                    "status": o.status.value if hasattr(o.status, "value") else str(o.status),
                    "total": float(o.total),
                    "discount_total": float(o.discount_total or 0),
                    "discount_code": o.discount_code,
                    "created_at": o.created_at,
                }
                for o in recent_orders
            ],
        }

    async def get_crm_analytics(self, company_id: int) -> Dict[str, Any]:
        customers = await self.list_customers_enriched(company_id, limit=500)
        total_customers = len(customers)

        segments = {"vip": 0, "recurrent": 0, "new": 0, "at_risk": 0, "inactive": 0}
        for c in customers:
            segments[c["segment"]] = segments.get(c["segment"], 0) + 1

        buyers = [c for c in customers if c["orders_count"] >= 1]
        repeat_buyers = [c for c in customers if c["orders_count"] >= 2]
        retention_rate = round((len(repeat_buyers) / len(buyers)) * 100, 1) if buyers else 0.0

        # Comparativa ventas cliente identificado vs anónimo
        ord_stmt = (
            select(
                Order.customer_id.is_not(None).label("is_identified"),
                func.count(Order.id),
                func.coalesce(func.sum(Order.total), 0),
                func.coalesce(func.sum(Order.discount_total), 0),
            )
            .where(Order.company_id == company_id, Order.status != OrderStatus.CANCELLED)
            .group_by("is_identified")
        )
        identified_rev = Decimal("0.00")
        identified_cnt = 0
        anon_rev = Decimal("0.00")
        anon_cnt = 0
        total_discounts = Decimal("0.00")

        for is_id, cnt, rev, disc in (await self.db.execute(ord_stmt)).all():
            total_discounts += Decimal(str(disc or 0))
            if is_id:
                identified_cnt = int(cnt or 0)
                identified_rev = Decimal(str(rev or 0))
            else:
                anon_cnt = int(cnt or 0)
                anon_rev = Decimal(str(rev or 0))

        avg_id = float((identified_rev / identified_cnt).quantize(Decimal("0.01"))) if identified_cnt else 0.0
        avg_anon = float((anon_rev / anon_cnt).quantize(Decimal("0.01"))) if anon_cnt else 0.0

        promo_cnt_stmt = select(func.count(Promotion.id)).where(
            Promotion.company_id == company_id, Promotion.is_active == True
        )
        active_promos = int((await self.db.execute(promo_cnt_stmt)).scalar() or 0)

        # Recomendaciones accionables basadas en datos reales
        recommendations: List[Dict[str, str]] = []
        if segments["at_risk"] > 0:
            recommendations.append(
                {
                    "type": "reactivation",
                    "title": f"{segments['at_risk']} cliente(s) frecuentes en riesgo de fuga",
                    "action": "Llevan más de 21 días sin comprar. Crea o envía un cupón de regreso (ej. 15% OFF) para recuperarlos esta semana.",
                }
            )
        if anon_cnt > identified_cnt and (anon_cnt + identified_cnt) >= 3:
            pct_anon = round((anon_cnt / (anon_cnt + identified_cnt)) * 100)
            recommendations.append(
                {
                    "type": "capture",
                    "title": f"El {pct_anon}% de tus pedidos no tienen cliente asociado en POS",
                    "action": "Pide el número de celular en caja ofreciendo puntos de fidelidad para subir la tasa de recompra.",
                }
            )
        if segments["new"] > 0:
            recommendations.append(
                {
                    "type": "second_visit",
                    "title": f"{segments['new']} cliente(s) nuevos listos para su 2da visita",
                    "action": "La segunda compra duplica la probabilidad de fidelización. Ofrece un topping o descuento en su próxima orden.",
                }
            )
        if segments["vip"] > 0:
            recommendations.append(
                {
                    "type": "vip",
                    "title": f"{segments['vip']} cliente(s) VIP sostienen tus ingresos recurrentes",
                    "action": "Premia su lealtad con una promoción exclusiva para segmento VIP o producto favorito de cortesía.",
                }
            )
        if not recommendations:
            recommendations.append(
                {
                    "type": "growth",
                    "title": "Comienza a registrar clientes en el POS",
                    "action": "Asocia cada venta a un teléfono para activar segmentación RFM, puntos y promociones automáticas.",
                }
            )

        return {
            "total_customers": total_customers,
            "customers_with_orders": len(buyers),
            "repeat_customers": len(repeat_buyers),
            "retention_rate_pct": retention_rate,
            "identified_revenue": float(identified_rev),
            "anonymous_revenue": float(anon_rev),
            "identified_orders_count": identified_cnt,
            "anonymous_orders_count": anon_cnt,
            "avg_ticket_identified": avg_id,
            "avg_ticket_anonymous": avg_anon,
            "total_discounts_granted": float(total_discounts),
            "active_promotions_count": active_promos,
            "segments": segments,
            "top_customers": customers[:8],
            "recommendations": recommendations,
        }

    # --- Promociones y Descuentos ---

    async def list_promotions(self, company_id: int, active_only: bool = False) -> List[Promotion]:
        stmt = select(Promotion).where(Promotion.company_id == company_id)
        if active_only:
            stmt = stmt.where(Promotion.is_active == True)
        stmt = stmt.order_by(Promotion.is_active.desc(), Promotion.created_at.desc())
        return list((await self.db.execute(stmt)).scalars().all())

    async def create_promotion(self, company_id: int, data: Dict[str, Any]) -> Promotion:
        code = str(data["code"]).strip().upper()
        existing = (
            await self.db.execute(
                select(Promotion).where(Promotion.company_id == company_id, Promotion.code == code)
            )
        ).scalar_one_or_none()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ya existe una promoción con el código '{code}'",
            )

        dtype = data.get("discount_type", "percentage")
        dval = Decimal(str(data.get("discount_value", 0)))
        if dtype == "percentage" and (dval <= 0 or dval > 100):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El porcentaje de descuento debe estar entre 1 y 100",
            )
        if dtype == "fixed" and dval <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El monto de descuento fijo debe ser mayor a 0",
            )

        promo = Promotion(
            company_id=company_id,
            code=code,
            name=data["name"].strip(),
            description=data.get("description"),
            discount_type=dtype,
            discount_value=dval,
            min_order_amount=Decimal(str(data.get("min_order_amount", 0))),
            max_discount_amount=(
                Decimal(str(data["max_discount_amount"]))
                if data.get("max_discount_amount") is not None
                else None
            ),
            target_segment=data.get("target_segment", "all"),
            min_loyalty_orders=int(data.get("min_loyalty_orders", 0)),
            usage_limit=data.get("usage_limit"),
            starts_at=data.get("starts_at"),
            ends_at=data.get("ends_at"),
            is_active=bool(data.get("is_active", True)),
        )
        self.db.add(promo)
        await self.db.commit()
        await self.db.refresh(promo)
        return promo

    async def update_promotion(
        self, company_id: int, promotion_id: int, updates: Dict[str, Any]
    ) -> Promotion:
        stmt = select(Promotion).where(
            Promotion.id == promotion_id, Promotion.company_id == company_id
        )
        promo = (await self.db.execute(stmt)).scalar_one_or_none()
        if not promo:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Promoción no encontrada")

        for field, val in updates.items():
            if val is not None and hasattr(promo, field):
                if field == "code":
                    val = str(val).strip().upper()
                setattr(promo, field, val)
        promo.updated_at = datetime.utcnow()
        self.db.add(promo)
        await self.db.commit()
        await self.db.refresh(promo)
        return promo

    async def evaluate_promotion(
        self,
        company_id: int,
        code: str,
        subtotal: Decimal,
        customer_id: Optional[int] = None,
    ) -> Tuple[Promotion, Decimal]:
        """Valida vigencias, segmento CRM y monto mínimo; retorna (Promotion, discount_amount)."""
        clean_code = code.strip().upper()
        stmt = select(Promotion).where(
            Promotion.company_id == company_id,
            Promotion.code == clean_code,
        )
        promo = (await self.db.execute(stmt)).scalar_one_or_none()
        if not promo or not promo.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El código promocional '{clean_code}' no existe o está inactivo",
            )

        now = datetime.utcnow()
        if promo.starts_at and now < promo.starts_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La promoción '{clean_code}' aún no ha iniciado",
            )
        if promo.ends_at and now > promo.ends_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La promoción '{clean_code}' ha expirado",
            )
        if promo.usage_limit is not None and promo.times_used >= promo.usage_limit:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La promoción '{clean_code}' alcanzó su límite de usos",
            )
        if subtotal < Decimal(str(promo.min_order_amount or 0)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Compra mínima de ${Decimal(str(promo.min_order_amount)):,.0f} COP requerida para '{clean_code}'",
            )

        # Validación de segmento CRM / fidelidad
        if promo.target_segment != "all" or (promo.min_loyalty_orders or 0) > 0:
            if not customer_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"La promoción '{clean_code}' requiere seleccionar un cliente registrado en el pedido",
                )
            detail = await self.get_customer_detail(company_id, customer_id)
            cust_seg = detail["segment"]
            cust_orders = detail["orders_count"]

            if cust_orders < (promo.min_loyalty_orders or 0):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"El cliente necesita al menos {promo.min_loyalty_orders} compra(s) previa(s) para usar '{clean_code}'",
                )

            if promo.target_segment != "all":
                # Clientes VIP también califican para promos de recurrentes
                allowed_segments = {promo.target_segment}
                if promo.target_segment == "recurrent":
                    allowed_segments.add("vip")
                if cust_seg not in allowed_segments:
                    seg_name = SEGMENT_LABELS.get(promo.target_segment, promo.target_segment)
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Promoción exclusiva para clientes del segmento '{seg_name}'",
                    )

        # Cálculo exacto del descuento
        dval = Decimal(str(promo.discount_value))
        if promo.discount_type == "percentage":
            discount = (subtotal * dval / Decimal("100")).quantize(Decimal("0.01"))
            if promo.max_discount_amount is not None:
                discount = min(discount, Decimal(str(promo.max_discount_amount)))
        else:
            discount = dval.quantize(Decimal("0.01"))

        discount = min(discount, subtotal)
        return promo, discount

    async def award_loyalty_points(
        self,
        company_id: int,
        customer_id: Optional[int],
        paid_total: Decimal,
        auto_commit: bool = False,
    ) -> int:
        """Otorga 1 punto de fidelidad por cada $1.000 COP pagados."""
        if not customer_id or paid_total <= 0:
            return 0
        points = int(Decimal(str(paid_total)) // Decimal("1000"))
        if points <= 0:
            return 0
        stmt = select(Customer).where(
            Customer.id == customer_id, Customer.company_id == company_id
        )
        cust = (await self.db.execute(stmt)).scalar_one_or_none()
        if not cust:
            return 0
        cust.loyalty_points = (cust.loyalty_points or 0) + points
        cust.updated_at = datetime.utcnow()
        self.db.add(cust)
        if auto_commit:
            await self.db.commit()
        return points
