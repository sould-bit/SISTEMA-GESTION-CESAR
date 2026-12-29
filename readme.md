# FastOps / SISALCHI — SaaS Multi-Tenant Modular

Plataforma SaaS multi-empresa y multi-sucursal con arquitectura **Monolito Modular Multi-Vertical** (base agnóstica con módulos activables por tenant para restaurantes, lavaderos de carros y otros negocios de servicios/retail).

## Estructura del Repositorio

```text
.
├── backend/              # API FastAPI, SQLModel/SQLAlchemy Async, Celery, Alembic y pruebas
│   ├── app/              # Núcleo, modelos, routers, servicios, schemas y tareas
│   ├── core/             # Utilidades multi-tenant
│   ├── data/seeds/       # Datos semilla de referencia
│   ├── migrations/       # Migraciones Alembic (head: c001_company_modules)
│   ├── scripts/          # Scripts de administración y seeding
│   ├── static/uploads/   # Almacenamiento local de imágenes
│   └── tests/            # Pruebas unitarias y de integración (P0/P1)
├── frontend/             # SPA React 18 + TypeScript + Vite + Tailwind + Redux + React Query
│   ├── src/              # Features (auth, genesis, admin, pos, cash, kitchen, setup, staff, branches)
│   ├── Dockerfile        # Build multi-stage servido con Nginx
│   └── nginx.conf
├── docs/                 # Documentación centralizada
│   ├── CHANGELOG_P0_P1.md
│   ├── GUIA_INICIO_Y_PRUEBAS.md
│   ├── desarrollo/
│   ├── frontend/
│   └── historico/
├── docker-compose.yml    # Orquestación completa (db, redis, backend, celery, frontend, admin tools)
└── manage.py             # CLI helper para Docker/BD/pruebas
```

## Stack Tecnológico

- **Backend:** Python 3.12, FastAPI, SQLModel, SQLAlchemy Async, PostgreSQL 16, Redis 7, Celery, Alembic, Socket.IO, ReportLab.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS 4, Redux Toolkit, TanStack Query, Axios, Socket.IO Client.
- **Seguridad:** JWT con `type` y `jti` + revocación en Redis, RBAC granular con caché defensiva, aislamiento multi-tenant/sucursal estricto, uploads validados por MIME/magic bytes/tamaño.

## Inicio Rápido

```powershell
# 1. Copiar variables de entorno (ajustar claves antes de producción)
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# 2. Levantar todo el stack
docker compose up --build -d

# 3. Aplicar migraciones
docker exec backend_FastOps alembic upgrade head
```

- Frontend: http://localhost:5173
- API Swagger: http://localhost:8000/docs

## Documentación Detallada

- **[Cambios implementados (P0 + P1 + Saneamiento)](docs/CHANGELOG_P0_P1.md)**
- **[Guía exacta de limpieza de ramas, inicio y pruebas paso a paso](docs/GUIA_INICIO_Y_PRUEBAS.md)**
