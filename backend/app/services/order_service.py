import logging
from typing import List, Optional
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from fastapi import HTTPException, status
from sqlmodel import col

from app.models.order import Order, OrderItem, OrderStatus
from app.models.branch import Branch
from app.models.company import Company
from app.models.payment import Payment, PaymentStatus
from app.core.modules import ModuleRegistry
from app.services.crm_service import CrmService
from app.services.order_counter_service import OrderCounterService
from app.models.product import Product
from app.schemas.order import OrderCreate, OrderRead, OrderItemRead, PaymentRead, OrderListResponse
from app.services.print_service import PrintService
from app.services.inventory_service import InventoryService
from app.services.recipe_service import RecipeService
from app.services.unit_conversion_service import UnitConversionService
from app.core.events import event_bus, EVENT_ORDER_CREATED
from app.models.modifier import ProductModifier, ModifierRecipeItem, OrderItemModifier
from collections import Counter
from sqlalchemy.orm import selectinload

logger = logging.getLogger(__name__)

class OrderService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.counter_service = OrderCounterService(db)
        self.print_service = PrintService(db)

    async def create_order(self, order_data: OrderCreate, company_id: int, user_id: Optional[int]) -> OrderRead:
        """
        Crea un nuevo pedido con validación de stock y precios actuales.
        Genera número de orden secuencial seguro y mantiene atomicidad transaccional.
        """
        try:
            # 0. Cargar empresa y configuración modular (inventario opcional vs obligatorio)
            company = await self.db.get(Company, company_id)
            if not company or not company.is_active:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Empresa no encontrada o inactiva",
                )
            use_inventory = ModuleRegistry.is_module_enabled(company, "inventory_bom")
            use_kitchen = ModuleRegistry.is_module_enabled(company, "restaurant_kitchen")

            # 0.1 Validar que la sucursal exista, esté activa y pertenezca a la empresa
            stmt_branch = select(Branch).where(
                Branch.id == order_data.branch_id,
                Branch.company_id == company_id,
                Branch.is_active == True,
            )
            res_branch = await self.db.execute(stmt_branch)
            if not res_branch.scalar_one_or_none():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Sucursal no encontrada o no pertenece a la empresa"
                )

            # 1. Obtener IDs únicos de productos solicitados (preservando líneas duplicadas)
            product_ids = list({item.product_id for item in order_data.items})
            
            # 2. Consultar productos en DB (para obtener precio real y validar existencia)
            stmt = select(Product).where(
                col(Product.id).in_(product_ids),
                Product.company_id == company_id,
                Product.is_active == True
            )
            result = await self.db.execute(stmt)
            products = result.scalars().all()
            
            # Validar que todos los productos existan y sean de la empresa
            if len(products) != len(product_ids):
                found_ids = {p.id for p in products}
                missing = set(product_ids) - found_ids
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, 
                    detail=f"Productos no válidos o inactivos: {missing}"
                )
            
            # Map products by ID for easy access
            db_products = {p.id: p for p in products}

            # 2.1 Obtener y validar Modificadores (incluyendo ingredient_ref para conversión de unidades)
            all_modifier_ids = []
            for item in order_data.items:
                if item.modifiers:
                    all_modifier_ids.extend(item.modifiers)
            
            db_modifiers = {}
            if all_modifier_ids:
                stmt_mod = select(ProductModifier).where(
                    col(ProductModifier.id).in_(all_modifier_ids),
                    ProductModifier.company_id == company_id
                ).options(
                    selectinload(ProductModifier.recipe_items).selectinload(ModifierRecipeItem.ingredient_ref)
                )
                result_mod = await self.db.execute(stmt_mod)
                db_modifiers = {m.id: m for m in result_mod.scalars().all()}
                
                missing_mods = set(all_modifier_ids) - set(db_modifiers.keys())
                if missing_mods:
                    logger.warning(f"⚠️ Modificadores solicitados no encontrados: {missing_mods}")

            # 3. Calcular totales y construir items (iterando todas las líneas, incluyendo duplicados)
            order_items: List[OrderItem] = []
            subtotal = Decimal("0.00")
            tax_total = Decimal("0.00")
            
            for user_item in order_data.items:
                pid = user_item.product_id
                product = db_products[pid]
                
                # Precio Base
                unit_price = product.price
                quantity = user_item.quantity
                
                # Calcular Monto Base
                line_base_total = unit_price * quantity
                
                # Procesar Modificadores
                item_modifiers_orm: List[OrderItemModifier] = []
                modifiers_subtotal = Decimal("0.00")
                
                if user_item.modifiers:
                    mod_counts = Counter(user_item.modifiers)
                    for mod_id, mod_qty in mod_counts.items():
                        if mod_id not in db_modifiers:
                            continue
                            
                        mod_obj = db_modifiers[mod_id]
                        cost_per_unit = mod_obj.extra_price * mod_qty
                        total_mod_cost = cost_per_unit * quantity
                        modifiers_subtotal += total_mod_cost
                        
                        item_modifiers_orm.append(OrderItemModifier(
                            modifier_id=mod_id,
                            unit_price=mod_obj.extra_price,
                            quantity=mod_qty * int(quantity),
                            cost_snapshot=Decimal("0.00")
                        ))

                # Totales de Línea
                line_subtotal = line_base_total + modifiers_subtotal
                
                # Tax (aplica a todo el subtotal)
                product_tax_rate = getattr(product, 'tax_rate', Decimal("0.00")) or Decimal("0.00")
                line_tax = line_subtotal * product_tax_rate
                
                # Crear Item
                item = OrderItem(
                    product_id=pid,
                    quantity=quantity,
                    unit_price=unit_price,
                    subtotal=line_subtotal,
                    tax_amount=line_tax,
                    notes=user_item.notes,
                    modifiers=item_modifiers_orm 
                )
                order_items.append(item)
                
                subtotal += line_subtotal
                tax_total += line_tax

            # 3.1 Evaluar promociones CRM o descuento manual
            discount_total = Decimal("0.00")
            applied_promotion = None
            discount_code: Optional[str] = None
            crm_service = CrmService(self.db)

            if order_data.promotion_code and order_data.promotion_code.strip():
                applied_promotion, discount_total = await crm_service.evaluate_promotion(
                    company_id=company_id,
                    code=order_data.promotion_code,
                    subtotal=subtotal,
                    customer_id=order_data.customer_id,
                )
                discount_code = applied_promotion.code
                applied_promotion.times_used = (applied_promotion.times_used or 0) + 1
                self.db.add(applied_promotion)
            elif order_data.manual_discount and order_data.manual_discount > 0:
                discount_total = min(Decimal(str(order_data.manual_discount)), subtotal).quantize(Decimal("0.01"))
                discount_code = "MANUAL"

            if subtotal > 0 and discount_total > 0:
                taxable_ratio = (subtotal - discount_total) / subtotal
                tax_total = (tax_total * taxable_ratio).quantize(Decimal("0.01"))
            else:
                tax_total = tax_total.quantize(Decimal("0.01"))

            delivery_fee = order_data.delivery_fee or Decimal("0.00")
            total = ((subtotal - discount_total) + tax_total + delivery_fee).quantize(Decimal("0.01"))

            # 4. Obtener Número de Orden Secuencial con prefijo según tipo
            order_number = await self.counter_service.get_next_number(
                company_id=company_id, 
                branch_id=order_data.branch_id,
                order_type=order_data.delivery_type
            )
            logger.info(f"🔢 Número de pedido generado: {order_number}")

            # 5. Inventory & Stock Management integration (SOLO si la empresa tiene activo inventory_bom)
            if use_inventory:
                inventory_service = InventoryService(self.db)
                recipe_service = RecipeService(self.db)
                conversion_service = UnitConversionService(self.db)
                
                for user_item in order_data.items:
                    pid = user_item.product_id
                    product = db_products[pid]
                    quantity = user_item.quantity
                    
                    # Check for Recipe
                    recipe = await recipe_service.get_recipe_by_product(pid, company_id)
                    
                    if recipe and recipe.is_active:
                        # Deduct Ingredients (FIFO) with unit conversion
                        for recipe_item in recipe.items:
                            qty_raw = float(Decimal(str(recipe_item.gross_quantity)) * Decimal(str(quantity)))
                            if recipe_item.ingredient and recipe_item.measure_unit and recipe_item.ingredient.base_unit:
                                try:
                                    qty_in_base = await conversion_service.convert(
                                        qty_raw, recipe_item.measure_unit, recipe_item.ingredient.base_unit
                                    )
                                except ValueError as conv_err:
                                    raise HTTPException(
                                        status_code=status.HTTP_400_BAD_REQUEST,
                                        detail=f"Error de conversión de unidades en receta '{recipe.name}': {conv_err}"
                                    )
                                qty_needed = Decimal(str(qty_in_base))
                            else:
                                qty_needed = Decimal(str(qty_raw))
                            
                            await inventory_service.update_ingredient_stock(
                                branch_id=order_data.branch_id,
                                ingredient_id=recipe_item.ingredient_id,
                                quantity_delta=-qty_needed,
                                transaction_type="SALE",
                                user_id=user_id,
                                reference_id=f"ORDER-{order_number}",
                                reason=f"Sale of {product.name} (Recipe)",
                                auto_commit=False
                            )
                    else:
                        # Deduct Product Directly (Legacy / Simple Product)
                        await inventory_service.update_stock(
                            branch_id=order_data.branch_id,
                            product_id=pid,
                            quantity_delta=-quantity,
                            transaction_type="SALE",
                            user_id=user_id,
                            reference_id=f"ORDER-{order_number}",
                            reason=f"Sale of {product.name}",
                            auto_commit=False
                        )
                    
                    # 5.1 Deduct Stock for Modifiers
                    if user_item.modifiers:
                        mod_counts = Counter(user_item.modifiers)
                        for mod_id, mod_qty in mod_counts.items():
                            if mod_id in db_modifiers:
                                mod_obj = db_modifiers[mod_id]
                                total_mod_applies = Decimal(str(quantity)) * Decimal(str(mod_qty))
                                
                                for mod_recipe_item in mod_obj.recipe_items:
                                    qty_raw_mod = float(Decimal(str(mod_recipe_item.quantity)) * total_mod_applies)
                                    
                                    if mod_recipe_item.ingredient_id:
                                        ing_ref = mod_recipe_item.ingredient_ref
                                        if ing_ref and mod_recipe_item.unit and ing_ref.base_unit:
                                            try:
                                                qty_mod_base = await conversion_service.convert(
                                                    qty_raw_mod, mod_recipe_item.unit, ing_ref.base_unit
                                                )
                                            except ValueError as conv_err:
                                                raise HTTPException(
                                                    status_code=status.HTTP_400_BAD_REQUEST,
                                                    detail=f"Error de conversión de unidades en modificador '{mod_obj.name}': {conv_err}"
                                                )
                                            qty_needed_mod = Decimal(str(qty_mod_base))
                                        else:
                                            qty_needed_mod = Decimal(str(qty_raw_mod))

                                        await inventory_service.update_ingredient_stock(
                                            branch_id=order_data.branch_id,
                                            ingredient_id=mod_recipe_item.ingredient_id,
                                            quantity_delta=-qty_needed_mod,
                                            transaction_type="SALE",
                                            user_id=user_id,
                                            reference_id=f"ORDER-{order_number}",
                                            reason=f"Extra {mod_obj.name} (Modifier Ing)",
                                            auto_commit=False
                                        )
                                    elif mod_recipe_item.ingredient_product_id:
                                        await inventory_service.update_stock(
                                            branch_id=order_data.branch_id,
                                            product_id=mod_recipe_item.ingredient_product_id,
                                            quantity_delta=-Decimal(str(qty_raw_mod)),
                                            transaction_type="SALE",
                                            user_id=user_id,
                                            reference_id=f"ORDER-{order_number}",
                                            reason=f"Extra {mod_obj.name} (Modifier Prod)",
                                            auto_commit=False
                                        )

            # 6. Crear la Orden (Cabecera)
            new_order = Order(
                company_id=company_id,
                branch_id=order_data.branch_id,
                order_number=order_number,
                status=OrderStatus.PENDING,
                subtotal=subtotal,
                discount_total=discount_total,
                tax_total=tax_total,
                total=total,
                promotion_id=applied_promotion.id if applied_promotion else None,
                discount_code=discount_code,
                customer_notes=order_data.customer_notes,
                
                # CRM (V5.0)
                customer_id=order_data.customer_id,
                delivery_type=order_data.delivery_type,
                delivery_address=order_data.delivery_address,
                delivery_notes=order_data.delivery_notes,
                delivery_fee=delivery_fee,
            )
            
            # Asociar items
            new_order.items = order_items
            
            # 8. Procesar Pagos Iniciales (si existen)
            if order_data.payments:
                for pay_data in order_data.payments:
                    payment = Payment(
                        company_id=company_id,
                        branch_id=order_data.branch_id,
                        user_id=user_id,
                        amount=pay_data.amount,
                        method=pay_data.method,
                        status=PaymentStatus.COMPLETED,
                        transaction_id=pay_data.transaction_id
                    )
                    new_order.payments.append(payment)
                
                # Actualizar estado si está pagado totalmente? 
                # Por ahora dejamos lógica simple: Si hay pagos >= total, podría pasar a CONFIRMED
                paid_amount = sum(p.amount for p in order_data.payments)
                if paid_amount >= total:
                    new_order.status = OrderStatus.CONFIRMED
                    if new_order.customer_id:
                        await crm_service.award_loyalty_points(
                            company_id=company_id,
                            customer_id=new_order.customer_id,
                            paid_total=total,
                            auto_commit=False,
                        )

            self.db.add(new_order)
            await self.db.commit()
            
            # 9. Refrescar y devolver con relaciones cargadas
            # Usando refresh normal a veces no carga relaciones, mejor query explicito
            # o confiar en lazy=selectin si está configurado (pero lo quitamos en otros modelos).
            # En Order model: items tiene lazy defaults (no selectin explícito en cambios recientes? Check model).
            # Order model: items relationship no tiene lazy="selectin" definido explícitamente en el snippet anterior.
            # Haremos una query de recarga segura.
            
            stmt_refresh = select(Order).where(Order.id == new_order.id)
            # Para asegurar carga de items y payments en la respuesta
            from sqlalchemy.orm import selectinload
            stmt_refresh = stmt_refresh.options(
                selectinload(Order.items).selectinload(OrderItem.product), 
                selectinload(Order.payments)
            )
            
            result = await self.db.execute(stmt_refresh)
            refreshed_order = result.scalar_one()
            
            logger.info(f"✅ Pedido creado: {order_number} (ID: {refreshed_order.id})")
            
            # 10. Trigger Print Job (Async - solo si cocina está activa)
            if use_kitchen:
                try:
                    await self.print_service.create_print_job(refreshed_order.id, company_id)
                except Exception as e:
                    # No fallamos el pedido si falla la impresión, solo logueamos
                    logger.error(f"⚠️ Error al enviar a impresión: {e}")

            # 11. Publicar evento de dominio (desacoplado de notificaciones/KDS)
            try:
                response_schema = self._build_order_response(refreshed_order)
                order_dict = response_schema.model_dump(mode='json')
                await event_bus.publish(
                    EVENT_ORDER_CREATED,
                    {
                        "order": order_dict,
                        "company_id": company_id,
                        "branch_id": order_data.branch_id,
                    },
                )
            except Exception as e:
                logger.error(f"⚠️ Error al publicar evento {EVENT_ORDER_CREATED}: {e}")

            return self._build_order_response(refreshed_order)

        except HTTPException:
            await self.db.rollback()
            raise
        except Exception as e:
            await self.db.rollback()
            import traceback
            logger.error(f"❌ Error al crear pedido: {e}\n{traceback.format_exc()}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Error interno al procesar el pedido"
            )

    async def list_orders(
        self,
        company_id: int,
        branch_id: Optional[int] = None,
        status_filter: Optional[OrderStatus] = None,
        delivery_type: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> OrderListResponse:
        """Lista pedidos paginados y filtrables con aislamiento multi-tenant."""
        filters = [Order.company_id == company_id]
        if branch_id is not None:
            filters.append(Order.branch_id == branch_id)
        if status_filter is not None:
            filters.append(Order.status == status_filter)
        if delivery_type:
            filters.append(Order.delivery_type == delivery_type)
        if date_from is not None:
            filters.append(Order.created_at >= date_from)
        if date_to is not None:
            filters.append(Order.created_at <= date_to)
        if search:
            filters.append(col(Order.order_number).ilike(f"%{search.strip()}%"))

        count_stmt = select(func.count(Order.id)).where(*filters)
        total = (await self.db.execute(count_stmt)).scalar() or 0

        stmt = (
            select(Order)
            .where(*filters)
            .options(
                selectinload(Order.items).selectinload(OrderItem.product),
                selectinload(Order.payments),
            )
            .order_by(Order.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        orders = (await self.db.execute(stmt)).scalars().all()
        return OrderListResponse(
            items=[self._build_order_response(o) for o in orders],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def get_order(self, order_id: int, company_id: int) -> OrderRead:
        from sqlalchemy.orm import selectinload
        stmt = select(Order).where(
            Order.id == order_id, 
            Order.company_id == company_id
        ).options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.payments)
        )
        
        result = await self.db.execute(stmt)
        order = result.scalar_one_or_none()
        
        if not order:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Pedido no encontrado")
            
        return self._build_order_response(order)

    async def update_status(self, order_id: int, new_status: OrderStatus, company_id: int, user: Optional['User'] = None) -> OrderRead:
        """
        Actualiza el estado de un pedido utilizando la Máquina de Estados.
        """
        # 1. Recuperar orden (reutilizamos get_order pero necesitamos el objeto ORM, no el Schema)
        # Asi que hacemos query manual similar a get_order pero sin serializar aun
        from sqlalchemy.orm import selectinload
        from app.services.order_state_machine import OrderStateMachine
        
        stmt = select(Order).where(
            Order.id == order_id, 
            Order.company_id == company_id
        ).options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.payments)
        )
        result = await self.db.execute(stmt)
        order = result.scalar_one_or_none()
        
        if not order:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Pedido no encontrado")

        # 2. Ejecutar Transición respetando el vertical de la empresa
        company = await self.db.get(Company, company_id)
        b_type = getattr(company, "business_type", "restaurant") if company else "restaurant"
        machine = OrderStateMachine(self.db, business_type=b_type)
        await machine.transition(order, new_status, user)
        
        # 3. Retornar actualizado
        return self._build_order_response(order)

    def _build_order_response(self, order: Order) -> OrderRead:
        """
        Transforma el modelo de BD a un esquema de respuesta OrderRead.
        Maneja manualmente la extracción de nombres de productos para evitar errores de validación.
        """
        items_read = []
        for item in order.items:
            items_read.append(OrderItemRead(
                id=item.id,
                product_id=item.product_id,
                product_name=item.product.name if item.product else "Desconocido",
                quantity=item.quantity,
                unit_price=item.unit_price,
                subtotal=item.subtotal,
                notes=item.notes
            ))

        payments_read = [
            PaymentRead.model_validate(p) for p in order.payments
        ]

        return OrderRead(
            id=order.id,
            order_number=order.order_number,
            branch_id=order.branch_id,
            company_id=order.company_id,
            status=order.status,
            subtotal=order.subtotal,
            discount_total=getattr(order, "discount_total", None) or Decimal("0.00"),
            tax_total=order.tax_total,
            total=order.total,
            promotion_id=getattr(order, "promotion_id", None),
            discount_code=getattr(order, "discount_code", None),
            customer_notes=order.customer_notes,
            created_at=order.created_at,
            updated_at=order.updated_at,
            
            # CRM
            customer_id=order.customer_id,
            delivery_type=order.delivery_type,
            delivery_address=order.delivery_address,
            delivery_notes=order.delivery_notes,
            delivery_fee=order.delivery_fee,

            items=items_read,
            payments=payments_read
        )
