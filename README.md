# MesaLibreUD — Reservas de almuerzos del comedor universitario

Sistema de reserva de cupos de almuerzo con **lista de espera y reasignación
automática de cupos**. Proyecto 5 · Informática I · Especialización en
Ingeniería de Software. Las decisiones de arquitectura están en
[`docs/adr/`](docs/adr/README.md):
[ADR 0001 — Reasignación de cupos](docs/adr/ADR_0001_reasignacion_de_cupos.md)
(v1.0, con diagramas C4, secuencia UML y despliegue) y
[ADR 0002 — API REST con DRF y OpenAPI](docs/adr/ADR_0002_api_rest_drf_openapi.md).
El archivo [`ADR_0001_Reasignacion_de_cupos.docx`](ADR_0001_Reasignacion_de_cupos.docx)
es el borrador 0.1 histórico.

## Decisión de arquitectura (ADR 0001)

**Alternativa A:** cuando se cancela una reserva confirmada, la **reasignación
ocurre en la misma transacción que la cancelación**, bajo un bloqueo del turno
(`SELECT … FOR UPDATE`). No hay proceso en segundo plano ni cola de mensajes.

La invariante central del sistema es:

```
entregados + confirmados pendientes de retiro ≤ cupos del turno
```

- **Django** para las vistas de estudiantes y personal.
- **PostgreSQL** para las solicitudes y las transacciones (consistencia
  inmediata, bloqueo por turno, índice único parcial).
- **Docker Compose** (Nginx + Django + PostgreSQL) como opción de despliegue en
  una instancia EC2 del sandbox de AWS Academy.

## Stack

| Componente | Tecnología |
|---|---|
| Backend / vistas | Django 5.2 (LTS), Python 3.12 en contenedor |
| Base de datos | PostgreSQL 16 |
| Servidor WSGI | Gunicorn |
| Balanceador | Nginx (1 vs 2 réplicas para el ensayo de escalamiento) |
| Despliegue | Docker Compose |

## Estructura del repositorio

```
mesalibre/          # Configuración del proyecto Django
reservas/           # App: modelos, servicios, vistas, admin, pruebas
  services.py       # Capa de dominio (solicitar, cancelar, retirar, promover)
  models.py         # Turno, Estudiante, Reserva, Entrega, EventoReserva
  views.py          # Vistas de estudiante y personal
  management/       # Comandos: crear_datos_demo, ensayo_escalamiento
  tests/            # Pruebas unitarias y de integración
templates/          # Plantillas de estudiante, personal y login
nginx/              # Configuración de Nginx
Dockerfile          # Imagen de Django/gunicorn
docker-compose.yml  # db + migrate + web + nginx
```

## Modelo de datos (resumen)

- **Turno**: `fecha`, `hora` (Bogotá), `cupos_totales` (`CHECK > 0`),
  `estado` (`ABIERTO`/`CERRADO`). `UNIQUE(fecha, hora)`.
- **Estudiante**: `usuario` (1:1 con Django), `codigo` único, `nombre`.
- **Reserva**: `turno`, `estudiante`, `estado`, `solicitada_en`, `confirmada_en`.
  Índice único parcial sobre `(turno, estudiante)` para estados activos
  (`EN_ESPERA`, `CONFIRMADA`, `ENTREGADA`) → "una solicitud activa por turno".
- **Entrega**: `reserva` (OneToOne, único → imposible retirar dos veces),
  `entregada_en`, `registrada_por`.
- **EventoReserva**: bitácora de solo inserción. Tipos: `SOLICITADA`,
  `CONFIRMADA`, `PUESTA_EN_ESPERA`, `CANCELADA`, `CUPO_REASIGNADO`, `ENTREGADA`.
  `reserva_relacionada` apunta a la reserva cancelada en una reasignación.

Los valores del tablero (entregados, pendientes, cupos libres, orden de espera)
**se calculan**, no se almacenan.

## Reglas de negocio (estados de una reserva)

| Desde | Evento | Hacia | Efecto |
|---|---|---|---|
| — | Solicitar, con cupo | `CONFIRMADA` | eventos `SOLICITADA` y `CONFIRMADA` |
| — | Solicitar, sin cupo | `EN_ESPERA` | eventos `SOLICITADA` y `PUESTA_EN_ESPERA` |
| `EN_ESPERA` | Cancelar | `CANCELADA` | sin reasignación |
| `CONFIRMADA` | Cancelar | `CANCELADA` | promueve al primero en espera |
| `EN_ESPERA` | Promoción | `CONFIRMADA` | evento `CUPO_REASIGNADO` |
| `CONFIRMADA` | Retirar | `ENTREGADA` | crea la entrega |
| `ENTREGADA` | Cancelar | rechazado (409) | — |
| `CANCELADA` | Cancelar | sin cambios | idempotente |
| `ENTREGADA` | Retirar | sin cambios | idempotente |

El orden de espera es `ORDER BY solicitada_en, id` (determinista; el `id` rompe
empates). Reglas confirmadas (ADR 0001 §7.3): al cerrar el turno, quienes siguen
en espera pasan a `EXPIRADA`; solo el estudiante titular cancela su reserva;
volver a pedir tras cancelar está permitido (reserva nueva, al final de la fila);
no se aceptan solicitudes en turnos cerrados o ya iniciados.

## Roles (grupos de Django)

| Grupo | Qué hace |
|---|---|
| `Administrador` | Crea turnos desde el panel `/admin/` |
| `Estudiante` | Solicita cupo, consulta estado, cancela |
| `Personal` | Registra retiros y consulta el tablero del turno |

## Configuración local (desarrollo)

Requisitos: Python 3.10+ y Docker (o un PostgreSQL accesible).

```bash
# 1. Entorno virtual y dependencias
python3.10 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. PostgreSQL de desarrollo (puerto 5433 para no chocar con otros servicios)
docker run -d --name mesalibre-postgres \
  -e POSTGRES_DB=mesalibre -e POSTGRES_USER=mesalibre -e POSTGRES_PASSWORD=mesalibre \
  -p 5433:5432 -v mesalibre_pgdata:/var/lib/postgresql/data postgres:16-alpine

# 3. Migraciones y datos demo
.venv/bin/python manage.py migrate
.venv/bin/python manage.py crear_datos_demo

# 4. Servidor de desarrollo
.venv/bin/python manage.py runserver
```

Usuarios demo (los crea `crear_datos_demo`):

| Usuario | Contraseña | Rol |
|---|---|---|
| `admin` | `admin123` | Administrador |
| `personal` | `personal123` | Personal |
| `ana`, `bruno`, `camila` | `demo12345` | Estudiante |

> Las credenciales por defecto son **solo para desarrollo local**. En producción
> se inyectan por variables de entorno / SSM (ver "Secretos").

## Endpoints

- `/` → redirige según el rol.
- `/accounts/login/` → inicio de sesión.
- Estudiante: `/estudiante/`, `/estudiante/turnos/<id>/solicitar/`,
  `/estudiante/reservas/<id>/`, `/estudiante/reservas/<id>/cancelar/`.
- Personal: `/personal/`, `/personal/turnos/<id>/tablero/`,
  `/personal/reservas/<id>/retirar/`.
- Admin: `/admin/`.

## Pruebas

Plan, trazabilidad requisito → caso y criterios de aceptación:
**[docs/pruebas/PLAN_DE_PRUEBAS.md](docs/pruebas/PLAN_DE_PRUEBAS.md)**.

| Reporte versionado | Contenido |
|---|---|
| [Informe de ejecución](docs/pruebas/reportes/INFORME_PRUEBAS.md) | Cada caso con requisito, entrada, esperado, **obtenido** y commit evaluado |
| [Cobertura](docs/pruebas/reportes/COBERTURA.md) | Cobertura de líneas por archivo |
| [Ficha por HTTP (BD migrada y limpia)](docs/pruebas/evidencias/integracion/RESUMEN.md) | Peticiones/respuestas HTTP, consulta SQL y comparación |

```bash
pip install -r requirements-dev.txt               # incluye coverage
python manage.py test reservas                    # 80 casos (requiere PostgreSQL)
python scripts/integracion_ficha.py               # ficha por HTTP en BD migrada y BD limpia
python scripts/generar_reportes_pruebas.py        # todo lo anterior + regenera los reportes
```

Niveles: unitarias por regla (U01–U30), integración y concurrencia real con
hilos, comandos e invariante (I01–I14), API funcional (A01–A11), contrato OpenAPI estricto (C01–C05)
y vistas web (W01–W09).

## Ensayo de escalamiento

Metodología: [docs/escalamiento/METODOLOGIA.md](docs/escalamiento/METODOLOGIA.md) ·
resultados: **[docs/escalamiento/RESULTADOS.md](docs/escalamiento/RESULTADOS.md)**.

- Objetivo: p95 < 300 ms en lecturas y escrituras, errores < 1 % y 0
  violaciones de la invariante en el historial.
- k6 desde una EC2 generadora aparte, con llegada a tasa constante y mezcla
  80/20 de lectura/escritura; 2 niveles (40 y 110 op/s) × 2 capacidades (1 y 2
  réplicas de `web` detrás de Nginx).

```bash
bash deploy/aws/generador.sh       # EC2 con k6
bash carga/ejecutar_ensayo.sh      # 4 ejecuciones + tabla de resultados
```

El comando `manage.py ensayo_escalamiento` sigue disponible como prueba rápida
dentro del proceso (sin HTTP).

## Despliegue con Docker Compose

```bash
cp .env.example .env   # completa los valores
docker compose up -d --build
```

Servicios: `db` (PostgreSQL con volumen), `migrate` (migraciones + datos demo +
estáticos, se ejecuta una vez), `web` (Django/gunicorn) y `nginx` (balanceador en
el puerto 80).

Para el ensayo de 1 vs 2 réplicas:

```bash
docker compose up -d --build --scale web=2
```

## Despliegue en AWS Academy y CI/CD

Guía completa y reproducible: **[docs/DESPLIEGUE_AWS.md](docs/DESPLIEGUE_AWS.md)** ·
evidencia: [docs/despliegue/EVIDENCIA_DESPLIEGUE.md](docs/despliegue/EVIDENCIA_DESPLIEGUE.md).

- `us-east-1`, EC2 `t3.small` (Amazon Linux 2023, IMDSv2) con Docker Compose:
  Nginx (TLS, 80→443) + Django/Gunicorn (1–2 réplicas) + PostgreSQL 16 en un
  volumen EBS. Sin Kubernetes (ADR 0001 §12.4).
- Secretos en **SSM Parameter Store** (SecureString), entregados a la instancia
  en memoria por SSH; nada de secretos en la imagen ni en el repositorio.

```bash
bash deploy/aws/aprovisionar.sh     # infraestructura (idempotente)
bash deploy/aws/desplegar.sh        # copia limpia del commit + despliegue + verificación
bash deploy/aws/verificar.sh        # evidencia saneada
bash deploy/aws/retirar.sh          # retiro de todos los recursos, verificado
```

**CI/CD (GitHub Actions):** [`ci.yml`](.github/workflows/ci.yml) ejecuta ruff,
bandit, pip-audit, las pruebas con PostgreSQL y cobertura, la integración HTTP,
el build de la imagen, Trivy y el SBOM CycloneDX, y publica en GHCR desde `main`.
[`deploy.yml`](.github/workflows/deploy.yml) despliega manualmente esa imagen
en la EC2 y corre la ficha como prueba de humo.

## Pendientes del ADR (sección 12)

- Confirmar las cuatro reglas de la sección 7.3.
- Verificar el acceso a SSM Parameter Store desde la EC2 con el LabRole.
- Confirmar región, tipo de instancia y presupuesto del sandbox.
- Confirmar acceso a Amazon ECR (o usar Docker Hub).
- Definir el objetivo medible del ensayo de escalamiento y completar la tabla 5.2.
- Decidir el alcance de la observabilidad (registros de Docker como mínimo).
