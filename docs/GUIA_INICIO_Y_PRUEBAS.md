# Guía de Inicio, Limpieza de Ramas y Pruebas

Esta guía contiene los comandos exactos (PowerShell) para dejar el repositorio en una sola rama de producción (`main`), levantar el sistema completo y probar cada flujo.

---

## 1. Limpieza de Ramas Git (Dejar solo `main`)

### Estado actual detectado
- **Local:** solo existe `main`.
- **Remoto (`origin`):**
  - **18 ramas ya mergeadas en `main`** (seguras para borrar):
    - `Tickek--roles-y-permisos`
    - `feat/menu-engineering-v4-1-13446092259140649451`
    - `feature/CRM`
    - `feature/admin-dashboard`
    - `feature/frontend-init`
    - `feature/phase-2.1-inventory`
    - `feature/phase-2.2-recipes`
    - `feature/reports`
    - `feature/ticket-9.1-reports-v2`
    - `feature/websockets-integration`
    - `frontend-jules`
    - `phase-6-printing`
    - `test_jules`
    - `ticket-3.2-middleware-mult-tenant`
    - `ticket_4.1-crud-productos`
    - `ticket_4.2-sistema-recetas`
    - `ticket_5.2-order_creation`
    - `ticket_5.3-estados_transiciones`
  - **4 ramas NO mergeadas en `main`** (revisa si contienen algo que quieras conservar antes de borrarlas):
    - `bolt-perf-tests-10347941434608678764`
    - `feat/panel-control`
    - `frontend-impl-complete-4397876874201182400`
    - `test-automatizados`

### Paso 1.1 — Des-trackear secretos y guardar cambios limpios en `main`
```powershell
# 1. Quitar .env del índice de Git (NO borra tus archivos locales)
git rm --cached .env backend/.env

# 2. Revisar cambios antes de confirmar
git status

# 3. Hacer commit de todo P0 + P1 + saneamiento estructural y subir a main
git add -A
git commit -m "chore: harden security (P0), real ops & modular core (P1), clean repo structure"
git push origin main
```

> **Importante:** Como `.env` y `backend/.env` estuvieron en el historial de Git, **rota `SECRET_KEY` y las contraseñas de PostgreSQL** antes de desplegar a producción.

### Paso 1.2 — Eliminar las 18 ramas remotas ya mergeadas
```powershell
$merged = @(
    "Tickek--roles-y-permisos",
    "feat/menu-engineering-v4-1-13446092259140649451",
    "feature/CRM",
    "feature/admin-dashboard",
    "feature/frontend-init",
    "feature/phase-2.1-inventory",
    "feature/phase-2.2-recipes",
    "feature/reports",
    "feature/ticket-9.1-reports-v2",
    "feature/websockets-integration",
    "frontend-jules",
    "phase-6-printing",
    "test_jules",
    "ticket-3.2-middleware-mult-tenant",
    "ticket_4.1-crud-productos",
    "ticket_4.2-sistema-recetas",
    "ticket_5.2-order_creation",
    "ticket_5.3-estados_transiciones"
)
foreach ($branch in $merged) {
    git push origin --delete $branch
}
git fetch --prune
```

### Paso 1.3 — (Opcional) Eliminar las 4 ramas NO mergeadas si confirmas descartarlas
```powershell
$unmerged = @(
    "bolt-perf-tests-10347941434608678764",
    "feat/panel-control",
    "frontend-impl-complete-4397876874201182400",
    "test-automatizados"
)
foreach ($branch in $unmerged) {
    git push origin --delete $branch
}
git fetch --prune
git branch -a
```
Resultado esperado: solo `main` y `remotes/origin/main`.

---

## 2. Opción A (Recomendada): Levantar Todo con Docker Compose

### Requisitos
- Docker Desktop encendido.

### Comandos paso a paso
```powershell
# 1. Si no tienes .env configurado, copia la plantilla y edita las claves
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# 2. Construir y levantar todos los servicios (db, redis, backend, celery, frontend, pgadmin, adminer)
docker compose up --build -d

# 3. Verificar que los contenedores estén activos
docker compose ps

# 4. Aplicar migraciones de base de datos (incluye c001_company_modules)
docker exec backend_FastOps alembic upgrade head

# 5. (Opcional — solo si la base de datos está vacía) Poblar datos de prueba
docker exec backend_FastOps python scripts/seed/master_seed.py

# Ver resumen sin escribir en BD (--dry-run) o reiniciar desde cero (--reset)
docker exec backend_FastOps python scripts/seed/master_seed.py --dry-run
docker exec backend_FastOps python scripts/seed/master_seed.py --reset
```

### Credenciales de Prueba (Semilla `master_seed.py`)

#### Tenant 1 (SIN Inventario + CRM + Wompi): **Cholados El Parque** (`slug: cholados` — vertical `food_express`)
| Usuario | Correo | Rol RBAC | Sucursal | Contraseña demo |
| --- | --- | --- | --- | --- |
| `admin` | `admin@cholados.com` | Administrador (`admin`) | Todas | `Cholados2026!` |
| `caja1` | `caja@cholados.com` | Cajero (`cashier`) | `PARQUE` | `Cholados2026!` |

Datos incluidos en `cholados`: **Sin inventario ni recetas** (`inventory_bom` y `restaurant_kitchen` apagados — ventas directas sin bloqueo de stock), 1 sucursal (`PARQUE`), 5 productos (*Cholado Valluno*, *Cholado Supremo con Helado*, *Lulada Valluna*, *Raspao*, *Ensalada de Frutas*), 3 toppings/adiciones, **4 clientes CRM** distribuidos en segmentos (`VIP`, `Recurrente`, `En Riesgo`, `Nuevo`), **3 promociones activas** (`CHOLADO15`, `VUELVE20`, `VIP3000`), 9 órdenes (incluyendo pagos en efectivo, tarjeta, Nequi y **Wompi**) y 1 caja abierta en `PARQUE`.

#### Tenant 2 (CON Inventario FIFO + Recetas + Domicilios): **Restaurante FastOps** (`slug: fastops` — vertical `restaurant`)
| Usuario | Correo | Rol RBAC | Sucursal | Contraseña demo |
| --- | --- | --- | --- | --- |
| `admin` | `admin@fastops.com` | Administrador (`admin`) | Todas | `FastOps2026!` |
| `gerente` | `gerente@fastops.com` | Gerente (`manager`) | Todas | `FastOps2026!` |
| `cajero1` | `cajero@fastops.com` | Cajero (`cashier`) | `MAIN` | `FastOps2026!` |
| `cocinero1` | `cocina@fastops.com` | Cocinero (`cook`) | `MAIN` | `FastOps2026!` |
| `domiciliario1` | `domicilios@fastops.com` | Repartidor (`delivery`) | `MAIN` | `FastOps2026!` |

Datos incluidos en `fastops`: 2 sucursales (`MAIN`, `NORTE`), 10 insumos FIFO (2 bajo mínimo para alertas: *Queso Cheddar* y *Tocineta Ahumada*), 5 platos con receta, 3 bebidas de venta directa 1:1, 4 modificadores, 3 clientes CRM, 6 órdenes (`ORD-0001` a `ORD-0006`) en distintos estados y **1 turno de caja abierto en `MAIN`** con base de `$ 200.000 COP`.

#### Tenant 3 (Multi-Vertical Lavadero): **AutoSpa Express** (`slug: autospa` — vertical `carwash`)
| Usuario | Correo | Rol RBAC | Sucursal | Contraseña demo |
| --- | --- | --- | --- | --- |
| `admin` | `admin@autospa.com` | Administrador (`admin`) | Todas | `AutoSpa2026!` |
| `operario1` | `operario@autospa.com` | Cajero (`cashier`) | `SEDE1` | `AutoSpa2026!` |

Datos incluidos en `autospa`: 1 sucursal (`SEDE1`), 3 insumos químicos (1 bajo mínimo: *Cera Carnauba Líquida*), 4 servicios de lavado/detailing, 2 clientes CRM y 2 órdenes (`WASH-0001`, `WASH-0002`).

### URLs disponibles
- **Frontend (Panel Admin, POS, Caja, Cocina):** http://localhost:5173
- **Backend API Docs (Swagger):** http://localhost:8000/docs
- **Health check API:** http://localhost:8000/health
- **Adminer (BD ligera):** http://localhost:8080
- **pgAdmin:** http://localhost:5051

### Ver logs / detener
```powershell
docker compose logs -f backend
docker compose down
```

---

## 3. Opción B: Levantar en Desarrollo Local (Hot Reload)

### Backend
Necesitas PostgreSQL y Redis corriendo (puedes levantar solo infra con `docker compose up -d db redis`).
```powershell
cd backend
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# Crear entorno virtual e instalar dependencias (usando uv o python)
uv venv .venv
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements_clean.txt

# Migraciones y servidor
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend (en otra terminal)
```powershell
cd frontend
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm install
npm run dev
```
Abre: http://localhost:5173

---

## 4. Ejecutar Pruebas Automatizadas y Build Frontend

### Con Docker
```powershell
# Suites nuevas de regresión P0, P1 y P2 (Express sin inventario + Wompi + CRM) + unitarios
docker exec -e USE_REAL_DB=false backend_FastOps pytest tests/integration/test_p0_security_and_integrity.py tests/integration/test_p1_operations_and_modules.py tests/integration/test_p2_express_wompi_crm.py tests/unit/ -v
```

### En local
```powershell
cd backend
$env:USE_REAL_DB = "false"
pytest tests/integration/test_p0_security_and_integrity.py tests/integration/test_p1_operations_and_modules.py tests/unit/ -v
```

### Compilar Frontend (validar TypeScript y bundle de producción)
```powershell
cd frontend
npm run build
```

---

## 5. Checklist de Prueba Funcional en Navegador

1. **Registro / Login:** Entra a http://localhost:5173/genesis para crear tu empresa de prueba (o `/login` si ejecutaste seed).
2. **Estado Tiempo Real:** En la esquina inferior del Sidebar verifica que el indicador diga `Sync: Live` (punto verde). Si dice `Sync: Offline`, revisa logs de `backend` (`/socket.io`).
3. **Configurar catálogo base:** Ve a **Cocina & Menú → Panel de Control** (`/admin/setup`) y crea al menos 1 categoría, 1 insumo (en `kg` con stock inicial), 1 producto con receta (ej. `200 g`) y 1 modificador/extra.
4. **Apertura de Caja:** Ve a **Caja** (`/admin/cash`), ingresa base inicial (ej. `100000`) y pulsa **Abrir Caja**.
5. **Venta en POS:** Ve a **POS** (`/admin/pos`):
   - Agrega el mismo producto **2 veces** con notas o modificadores distintos.
   - Selecciona `Domicilio` con un valor de envío (ej. `5000`) y marca **Registrar pago inmediato**.
   - Crea la orden y descarga **Ticket PDF** y **Comanda PDF**.
   - Verifica en `/admin/inventory` que se descontó el insumo en `kg` correctamente (`0.4 kg`).
6. **Operación en Pedidos:** Ve a **Pedidos** (`/admin/orders`):
   - Prueba vista **Kanban** y vista **Lista**.
   - Avanza el estado del pedido y prueba filtros por tipo/estado/número.
   - Abre **Detalle**, verifica pagos y prueba **Reembolsar** (o **Cancelar Pedido** en otra orden para comprobar que devuelve stock).
7. **Dashboard real:** Ve a **Dashboard** (`/admin/dashboard`), cambia entre **Hoy / 7 días / 30 días** y verifica que los KPIs, métodos de pago, top productos y tabla reciente reflejen tu venta real.
8. **Prueba Multi-Vertical (Lavadero):** En http://localhost:8000/docs autorízate con tu Bearer token y ejecuta `PUT /config/modules` con:
   ```json
   {
     "business_type": "carwash",
     "enabled_modules": ["carwash_vehicles", "carwash_bays"]
   }
   ```
   Recarga el navegador: el menú **Cocina & Menú** se oculta, el subtítulo del Sidebar cambia a `Lavadero` y las etiquetas de estado pasan a `Recepción → En Espera → En Lavado / Bahía → Control Calidad / Listo`.
