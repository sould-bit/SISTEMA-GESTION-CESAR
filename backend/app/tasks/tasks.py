from celery import shared_task
import logging
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from app.config import settings
from app.services.print_service import PrintService

logger = logging.getLogger(__name__)


async def _run_with_fresh_session(coro_fn):
    """
    Crea un AsyncEngine con NullPool y una AsyncSession dedicados al event loop
    de esta invocación de Celery, evitando errores 'Future attached to a different loop'.
    """
    db_url = settings.DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://")
    task_engine = create_async_engine(db_url, poolclass=NullPool, echo=False)
    task_session_maker = sessionmaker(
        bind=task_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    try:
        async with task_session_maker() as session:
            try:
                result = await coro_fn(session)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise
    finally:
        await task_engine.dispose()


async def process_print_job_async(job_id: int):
    """Wrapper asíncrono con sesión aislada por event loop para Celery."""
    async def _run(session: AsyncSession):
        service = PrintService(session)
        await service.process_print_job(job_id)

    await _run_with_fresh_session(_run)


@shared_task(name="print_order_task")
def print_order_task(job_id: int):
    """
    Tarea de Celery para procesar trabajos de impresión.
    Ejecuta el servicio asíncrono en un event loop limpio.
    """
    logger.info(f"⚡ CELERY: Iniciando tarea para Job ID {job_id}")
    
    try:
        asyncio.run(process_print_job_async(job_id))
        return {"status": "success", "job_id": job_id}
        
    except Exception as e:
        logger.error(f"❌ CELERY ERROR: {e}")
        return {"status": "error", "error": str(e)}


# ============================================================
# MENU ENGINEERING TASKS
# ============================================================

async def deduct_inventory_async(branch_id: int, product_id: int, quantity: int, user_id: int, order_id: str):
    """Wrapper asíncrono con sesión aislada por event loop para Celery."""
    from app.services.inventory_service import InventoryService

    async def _run(session: AsyncSession):
        service = InventoryService(session)
        await service.process_recipe_deduction(
            branch_id=branch_id,
            product_id=product_id,
            quantity_sold=quantity,
            user_id=user_id,
            reference_id=order_id
        )

    await _run_with_fresh_session(_run)


@shared_task(name="deduct_inventory_from_order_task")
def deduct_inventory_from_order_task(branch_id: int, product_id: int, quantity: int, user_id: int, order_id: str):
    """
    Tarea de Celery para descontar inventario de forma asíncrona.
    
    Flujo:
    1. Verifica si el producto tiene receta activa.
    2. Si tiene, descuenta ingredientes según la receta.
    3. Si no tiene, descuenta stock del producto directamente.
    """
    logger.info(f"⚡ CELERY: Deducción de inventario para Producto {product_id}, Orden {order_id}")
    
    try:
        asyncio.run(deduct_inventory_async(branch_id, product_id, quantity, user_id, order_id))
        return {"status": "success", "product_id": product_id, "order_id": order_id}
    except Exception as e:
        logger.error(f"❌ CELERY ERROR (Inventory): {e}")
        return {"status": "error", "error": str(e)}

