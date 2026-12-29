# Changelog — Remediación P0, Operación Real P1 y Saneamiento

Este documento registra todos los cambios implementados desde la **Misión 01 (Auditoría Integral)** hasta el saneamiento estructural del repositorio.

---

## Bloque P0 — Seguridad, Multi-Tenancy, RBAC e Integridad de Datos

### Fase 1: Remediación de Seguridad Crítica y Secretos
- **Higiene de secretos:**
  - Saneado `.gitignore` (eliminada la línea `/` aislada y rutas absolutas locales).
  - Creados `.env.example`, `backend/.env.example` y `frontend/.env.example` sin valores sensibles.
  - En `docker-compose.yml`: eliminadas credenciales literales de `pgAdmin`, eliminado `--protected-mode no` en Redis, y `USE_REAL_DB` ahora es `${USE_REAL_DB:-false}`.
  - En `backend/tests/conftest.py`: eliminadas credenciales hardcoded; usa `sqlite+aiosqlite:///:memory:` por defecto cuando `USE_REAL_DB != "true"`.
- **Hardening de subida de archivos (`backend/app/routers/uploads.py`):**
  - `POST /uploads/` ahora exige autenticación (`get_current_user`), valida extensión, `content_type`, límite máximo de 5 MB por chunks y *magic bytes* de imagen.
  - `GET /uploads/{filename}` bloquea *path traversal* (`/`, `\`, `..` y verificación con `resolve().is_relative_to(...)`).
- **Ciclo de vida JWT y Auth:**
  - `backend/app/utils/security.py`: agregados `type` (`access`/`refresh`) y `jti` (UUID) a los tokens JWT.
  - `backend/app/core/redis.py`: helpers `revoke_token` y `is_token_revoked` (fail-open con log de advertencia si Redis no está disponible).
  - `backend/app/auth_deps.py`: rechaza tokens `refresh` y `customer` en endpoints de staff y valida revocación por `jti`.
  - `backend/app/routers/auth.py` + `backend/app/services/auth_service.py`: `POST /auth/refresh` soporta `refresh_token` en el body JSON; `POST /auth/logout` revoca el token actual en Redis; `verify_password` se ejecuta en `run_in_threadpool` para no bloquear el event loop.
  - `backend/app/services/registration_service.py`: tokens emitidos con formato consistente y permisos del rol `admin`.
- **Otros cierres de exposición:**
  - `backend/app/routers/customers.py`: login inseguro solo por teléfono deshabilitado (`501`) salvo `ALLOW_INSECURE_CUSTOMER_LOGIN=true` en `backend/app/config.py`.
  - `backend/app/main.py`: eliminado `body` de respuestas de error `422` y protegido `GET /bd-test` con autenticación sin exponer `str(e)`.

### Fase 2: Aislamiento Multi-Tenant (IDOR) y Cobertura RBAC
- **Resolución de sucursal segura:**
  - Corregido `backend/core/multi_tenant.py` (`from sqlmodel import select`, `Branch.company_id == current_user.company_id`).
  - Añadido `resolve_user_branch_id` en `backend/app/core/branch_access.py`, eliminando los fallbacks `branch_id = 1` en `cash_service.py`, `ingredients.py`, `kitchen_production.py` e `intelligence.py`.
- **Cierre de IDOR cross-tenant:**
  - Validación explícita de `company_id` / `branch_id` en `cash`, `products/beverage`, `ingredients/transactions/{id}/revert`, `inventory`, `inventory-counts`, `kitchen/production/batch/{id}`, `intelligence`, `modifiers`, `orders`, `recipes`, `delivery` y `storefront`.
- **Cobertura RBAC total:**
  - Actualizado `backend/app/core/rbac_defaults.py` con permisos faltantes (`audit.read`, `categories.update`, `categories.delete`, `customers.read`, `customers.create`, `delivery.read`, `delivery.manage`).
  - Aplicado `@require_permission(...)` en los 16 routers que no lo tenían (`audit`, `cash`, `category`, `customers` staff, `delivery`, `ingredients`, `intelligence`, `inventory_count`, `kitchen_production`, `menu_engineering`, `modifiers`, `order`, `payment`, `recipe`, `tickets`, `users/fix-roles`).
  - Reactivada caché Redis RBAC defensiva en `backend/app/services/permission_service.py` y eliminados `print("DEBUG: ...")`.
  - Protegidas las rutas `/kitchen/*` con `<PermissionGuard>` en `frontend/src/routes/router.tsx`.

### Fase 3: Integridad Transaccional y Corrección de Bugs
- **Atomicidad:** agregado parámetro `auto_commit: bool = True` en `InventoryService` para evitar commits parciales dentro de `OrderService`, `ProductionService` y `BeverageService`.
- **Pedidos (`OrderService` + `OrderStateMachine`):**
  - Eliminada sobrescritura de líneas duplicadas del mismo `product_id` con distintos modificadores/notas.
  - Añadido y sumado `delivery_fee` en `OrderCreate` y `Order`.
  - Conversión de unidades (`UnitConversionService`) al descontar stock de recetas y modificadores.
  - Restauración idempotente de stock al cancelar pedidos (`ORDER_CANCEL_RESTORE`) y resolución real de rol (`user_role.code` + mapa legacy).
  - Ejecución de `_run_post_commit_hooks` tras commit.
- **Costos, Merma y Rollback:**
  - Corregido cálculo de costo en `CostEngineService` y `RecipeItem.calculate_cost` (conversión de unidades + costo sobre cantidad bruta retirada).
  - Validación en `ProductionService.revert_production_by_output_batch` para impedir revertir lotes ya consumidos parcialmente.
  - Corregido desempaquetado en `InventoryService.revert_ingredient_transaction`.
  - Vinculación de `product.active_recipe_id` al crear recetas y bebidas 1:1.
- **Crashes y consistencia:**
  - Corregido `backend/app/routers/inventory.py` (`select`, `AsyncSession`, `selectinload`).
  - Corregido `DeliveryService.get_available_drivers` (`selectinload(User.user_role)` + roles `delivery`/`repartidor`/`domiciliario`) y transición a `DELIVERED` vía `OrderStateMachine`.
  - Filtrado `Payment.status == PaymentStatus.COMPLETED` en arqueos de caja y turnos de domiciliarios.
  - `PaymentService.process_payment`: bloqueo pesimista (`with_for_update` en PostgreSQL) y registro en `OrderAudit`.
  - `MenuEngineeringService`: estados válidos de `OrderStatus` y eliminación de N+1 en recetas.
  - `PrintService`: timestamps UTC timezone-aware.
  - `database.py`: agregado `pool_pre_ping=True`.
  - Frontend `kitchen.service.ts`: corregido `PATCH` → `PUT /products/{id}`.

---

## Bloque P1 — Operación Real y Arquitectura Modular Multi-Vertical

### Fase 4: Ciclo Operativo Real
- **Backend:**
  - `GET /orders/` paginado y filtrable por sucursal, estado, tipo, fechas y búsqueda (`order.py`, `order_service.py`, `schemas/order.py`).
  - `POST /payments/{payment_id}/refund` con auditoría `ORDER_REFUND` y aislamiento multi-tenant (`payment.py`, `payment_service.py`, `schemas/payment.py`).
  - Socket.IO unificado en `python-jose` con control de revocación y CORS explícito (`websockets.py`), montado en `/socket.io` en `main.py`.
  - Fix Celery + AsyncPG (`tasks.py`): engine `NullPool` y sesión aislada por invocación para evitar errores de event loop.
- **Frontend:**
  - Nuevos servicios: `frontend/src/features/orders/orders.service.ts` y `frontend/src/features/cash/cash.service.ts`.
  - Hook de tiempo real: `frontend/src/hooks/useRealtimeOrders.ts`.
  - `DashboardPage.tsx`: reemplazados todos los mocks por métricas reales (`/reports/dashboard`, `/orders/`, alertas de stock de `/ingredients/`).
  - `OrdersPage.tsx`: reemplazados todos los mocks por Kanban y Lista reales, filtros, avance de estado, cancelación, descarga PDF con Bearer token, pagos y reembolsos.
  - Nuevas pantallas: `PosPage.tsx` (`/admin/pos`) y `CashPage.tsx` (`/admin/cash`).

### Fase 5: Arquitectura Modular Multi-Vertical
- **Modelo y migración:**
  - Agregados `business_type` y `enabled_modules` a `Company` (`backend/app/models/company.py`).
  - Creada migración Alembic `backend/migrations/versions/c001_add_company_vertical_modules.py` (revisa `9ca592b555ad`; **pendiente de ejecutar**).
- **Módulos, Workflows y EventBus:**
  - `backend/app/core/modules.py` (`ModuleRegistry` con presets `restaurant`, `carwash`, `generic`) y router `GET/PUT /config/modules` (`backend/app/routers/modules.py`).
  - `backend/app/core/workflows.py` (etiquetas y transiciones por vertical) integrado en `OrderStateMachine`.
  - `backend/app/core/events.py` + `backend/app/core/event_handlers.py` desacoplando `OrderService` y `OrderStateMachine` de notificaciones/KDS.
- **Shell Frontend Dinámico:**
  - `frontend/src/config/moduleRegistry.ts` y `frontend/src/hooks/useCompanyModules.ts`.
  - `Sidebar.tsx` y `Header.tsx` actualizados para renderizar nombre de empresa, sucursal, vertical, módulos activos y estado real de WebSocket (`Sync: Live` / `Sync: Offline`).

---

## Pruebas de Regresión Creadas
- `backend/tests/integration/test_p0_security_and_integrity.py`
- `backend/tests/integration/test_p1_operations_and_modules.py`

---

## Saneamiento y Reorganización de Carpetas
- Renombrado `panel admin y operativo/` → `frontend/` e integrado en `docker-compose.yml` (`frontend_FastOps`, puerto `5173`).
- Centralizada toda la documentación en `docs/` (`docs/desarrollo/`, `docs/frontend/`, `docs/historico/`).
- Eliminados archivos basura y temporales en raíz (`.sf/`, `data/`, CSVs/TXTs de trazas, scripts `debug_*.py`/`fix_*.py`/`verify_*.py`).
- Eliminados 23 scripts de depuración y archivos temporales sueltos en `backend/` + `backend/scripts/.coverage` + `backend/static/uploads/test.txt`.
- Eliminados archivos de caché y código muerto confirmado en `frontend/` (`.vite/`, `vite.config.ts.timestamp-*.mjs`, `tailwind.config.js.bak`, `IngredientsPage.tsx`, `MenuEngineeringPage.tsx`, `src/components/RecipeBuilder.tsx`).
