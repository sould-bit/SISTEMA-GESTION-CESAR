"""
Router de Pagos en Línea Wompi Colombia.
Incluye configuración por empresa, generación de link/firma SHA-256, Webhook oficial y simulador Sandbox.
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth_deps import get_current_user
from app.core.permissions import require_permission
from app.database import get_session
from app.models.company import Company
from app.models.user import User
from app.services.wompi_service import WompiService

router = APIRouter(prefix="/payments/wompi", tags=["Payments - Wompi"])


class WompiConfigUpdate(BaseModel):
    wompi_enabled: Optional[bool] = None
    wompi_environment: Optional[str] = Field(default=None, pattern="^(sandbox|production)$")
    wompi_public_key: Optional[str] = None
    wompi_integrity_secret: Optional[str] = None
    wompi_events_secret: Optional[str] = None
    wompi_redirect_url: Optional[str] = None


class WompiCheckoutRequest(BaseModel):
    order_id: int
    redirect_url: Optional[str] = None


class WompiSimulateRequest(BaseModel):
    status: str = Field(default="APPROVED", pattern="^(APPROVED|DECLINED|ERROR)$")


@router.get("/config")
@require_permission("settings.read")
async def get_wompi_config(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Obtiene la configuración pública/enmascarada de Wompi para la empresa actual."""
    company = await session.get(Company, current_user.company_id)
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa no encontrada")
    return WompiService(session).get_public_company_config(company)


@router.put("/config")
@require_permission("settings.update")
async def update_wompi_config(
    payload: WompiConfigUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Actualiza llaves y entorno (sandbox/production) de Wompi para la empresa actual."""
    return await WompiService(session).update_company_config(
        company_id=current_user.company_id,
        updates=payload.model_dump(exclude_unset=True),
    )


@router.post("/checkout")
@require_permission("orders.create")
async def create_wompi_checkout(
    payload: WompiCheckoutRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Genera referencia única, firma SHA-256 de integridad y link de Web Checkout Wompi."""
    return await WompiService(session).create_checkout_session(
        order_id=payload.order_id,
        company_id=current_user.company_id,
        user_id=current_user.id,
        redirect_url=payload.redirect_url,
    )


@router.post("/webhook")
async def receive_wompi_webhook(
    request: Request,
    x_event_checksum: Optional[str] = Header(default=None, alias="X-Event-Checksum"),
    session: AsyncSession = Depends(get_session),
):
    """
    Endpoint público para recibir eventos `transaction.updated` desde Wompi.
    Verifica criptográficamente `X-Event-Checksum` / `signature.checksum` con el secreto de eventos.
    """
    try:
        payload: Dict[str, Any] = await request.json()
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="JSON inválido")
    return await WompiService(session).process_webhook_event(
        payload=payload,
        header_checksum=x_event_checksum,
    )


@router.post("/simulate/{reference}")
@require_permission("orders.update")
async def simulate_wompi_payment(
    reference: str,
    payload: WompiSimulateRequest = WompiSimulateRequest(),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Simula confirmación firmada de Wompi en entorno Sandbox para pruebas locales."""
    return await WompiService(session).simulate_sandbox_webhook(
        reference=reference,
        company_id=current_user.company_id,
        wompi_status=payload.status,
    )
