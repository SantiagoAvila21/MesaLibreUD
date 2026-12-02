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
python manage.py test reservas                    # 65 casos (requiere PostgreSQL)
python scripts/integracion_ficha.py               # ficha por HTTP en BD migrada y BD limpia
python scripts/generar_reportes_pruebas.py        # todo lo anterior + regenera los reportes
```

Niveles: unitarias por regla (U01–U30), integración y concurrencia real con
hilos (I01–I10), API funcional (A01–A11), contrato OpenAPI estricto (C01–C05)
y vistas web (W01–W09).

## Ensayo de escalamiento

```bash
.venv/bin/python manage.py ensayo_escalamiento --cupos 100 --solicitudes 500 --hilos 20
```

Abre un turno y dispara solicitudes simultáneas midiendo solicitudes/s, latencia
p95 y errores; al final verifica que la invariante se mantiene. El bloqueo por
turno es el recurso limitante esperado (ADR 0001, sección 6.2).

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

## Despliegue en AWS Academy (pendiente de credenciales)

- Región `us-east-1`, una VPC con subred pública y un security group que abre
  80/443 y limita el 22 a la IP del desarrollador.
- Una **EC2** con Docker Compose + un **volumen EBS** para PostgreSQL.
- Una segunda EC2 para el generador de carga (no compite por CPU con la app).
- El **LabRole** se adjunta a las instancias por el perfil de instancia existente.

### Secretos (ADR 0001, sección 10.3)

`AWS Secrets Manager` no está habilitado en el laboratorio. Orden de preferencia:

1. **SSM Parameter Store (`SecureString`)** — preferido, a verificar desde la EC2.
2. **Docker secrets desde GitHub Secrets** — plan B.
3. **Archivo `.env`** — último recurso.

## Pendientes del ADR (sección 12)

- Confirmar las cuatro reglas de la sección 7.3.
- Verificar el acceso a SSM Parameter Store desde la EC2 con el LabRole.
- Confirmar región, tipo de instancia y presupuesto del sandbox.
- Confirmar acceso a Amazon ECR (o usar Docker Hub).
- Definir el objetivo medible del ensayo de escalamiento y completar la tabla 5.2.
- Decidir el alcance de la observabilidad (registros de Docker como mínimo).
