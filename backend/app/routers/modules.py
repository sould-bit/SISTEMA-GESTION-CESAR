"""
Router de Configuración de Módulos y Vertical de Negocio.
Permite consultar y ajustar qué capacidades están activas para la empresa (tenant).
"""

from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.auth_deps import get_current_user
from app.core.permissions import require_permission
from app.core.modules import ModuleRegistry, VERTICAL_PRESETS
from app.core.workflows import get_workflow
from app.models.company import Company
from app.models.user import User

router = APIRouter(prefix="/config/modules", tags=["Configuration - Modules"])


class CompanyModulesUpdate(BaseModel):
    business_type: Optional[str] = None
    enabled_modules: Optional[List[str]] = None


def _build_response(company: Company) -> dict:
    business_type = getattr(company, "business_type", None) or "restaurant"
    enabled_modules = ModuleRegistry.resolve_company_modules(company)
    workflow = get_workflow(business_type)
    return {
        "company_id": company.id,
        "company_name": company.name,
        "business_type": business_type,
        "enabled_modules": enabled_modules,
        "available_modules": [m.model_dump() for m in ModuleRegistry.list_modules()],
        "available_verticals": ModuleRegistry.list_verticals(),
        "workflow": workflow.to_dict(),
    }


@router.get("")
async def get_company_modules(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Retorna la configuración de vertical y módulos activos de la empresa."""
    company = await session.get(Company, current_user.company_id)
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa no encontrada")
    return _build_response(company)


@router.put("")
@require_permission("settings.update")
async def update_company_modules(
    payload: CompanyModulesUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Actualiza el vertical de negocio y/o los módulos activos para la empresa."""
    company = await session.get(Company, current_user.company_id)
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa no encontrada")

    new_business_type = payload.business_type if payload.business_type is not None else company.business_type
    if new_business_type not in VERTICAL_PRESETS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Vertical no soportado: '{new_business_type}'. Opciones: {', '.join(VERTICAL_PRESETS.keys())}",
        )

    company.business_type = new_business_type

    if payload.enabled_modules is not None:
        try:
            company.enabled_modules = ModuleRegistry.validate_modules(payload.enabled_modules)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    elif payload.business_type is not None:
        # Si cambia de vertical sin lista explícita, aplicar el preset del vertical
        company.enabled_modules = ModuleRegistry.get_preset(new_business_type)

    company.updated_at = datetime.utcnow()
    session.add(company)
    await session.commit()
    await session.refresh(company)

    return _build_response(company)
