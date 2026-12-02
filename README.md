# MesaLibreUD — Reservas de almuerzos del comedor universitario

Reserva de cupos de almuerzo por turno, con **lista de espera y reasignación
automática** cuando alguien cancela. Proyecto integrador · Grupo 5 · Informática I.
Equipo: Santiago Avila Gomez y Santiago Sánchez Moya. Licencia [MIT](LICENSE).

| | |
|---|---|
| **Versión** | Etiqueta `v1.0.0` sobre `main`; cada imagen se identifica por commit (`sha-<commit>`) y digest (resumen del CI) |
| **Decisión principal** | [ADR 0001](docs/adr/ADR_0001_reasignacion_de_cupos.md) (v1.1): reasignar en la **misma transacción** que la cancelación, bajo `SELECT … FOR UPDATE` del turno |
| **Invariante** | `entregas + confirmadas pendientes de retiro ≤ cupos del turno`, verificada en todo el historial |
| **Sustentación** | [docs/SUSTENTACION.md](docs/SUSTENTACION.md): matriz RA1–RA10 → evidencia, guion de 15 min y preguntas |

## Índice de evidencias

| Tema | Documento |
|---|---|
| Arquitectura (C4, UML, escenarios de calidad, compromisos, previsto vs. medido) | [ADR 0001](docs/adr/ADR_0001_reasignacion_de_cupos.md) · [ADR 0002 — API REST con DRF y OpenAPI](docs/adr/ADR_0002_api_rest_drf_openapi.md) |
| Contrato de la API | [docs/api/openapi.yaml](docs/api/openapi.yaml) · interactivo en `/api/docs/` |
| Pruebas | [Plan](docs/pruebas/PLAN_DE_PRUEBAS.md) · [informe con commit](docs/pruebas/reportes/INFORME_PRUEBAS.md) (83/83) · [cobertura](docs/pruebas/reportes/COBERTURA.md) (96 %) · [ficha por HTTP en BD migrada y limpia](docs/pruebas/evidencias/integracion/RESUMEN.md) |
| Despliegue en AWS y CI/CD | [Guía](docs/DESPLIEGUE_AWS.md) · [evidencia](docs/despliegue/EVIDENCIA_DESPLIEGUE.md) · [desde clon limpio](docs/despliegue/CLON_LIMPIO.md) |
| Escalamiento | [Conclusiones](docs/escalamiento/README.md) · [metodología](docs/escalamiento/METODOLOGIA.md) · [resultados](docs/escalamiento/RESULTADOS.md) |
| Operación y observabilidad | [SLI/SLO, logs, alerta, fallos, respaldo y runbook](docs/operacion/README.md) |
| Seguridad | [Modelo de amenazas STRIDE](docs/seguridad/MODELO_AMENAZAS.md) · [análisis y SBOM](docs/seguridad/ANALISIS.md) |
| IA, deuda y terceros | [Registro de uso de IA](docs/IA/REGISTRO_USO_IA.md) · [deuda técnica](docs/DEUDA_TECNICA.md) · [atribuciones](docs/ATRIBUCIONES.md) |

## Stack y justificación

| Componente | Tecnología | Por qué |
|---|---|---|
| Aplicación | Django 5.2 LTS + Django REST Framework, Python 3.12 | ORM con transacciones y `select_for_update`, migraciones, admin y autenticación incluidos; DRF + drf-spectacular generan el contrato OpenAPI desde el código ([ADR 0002](docs/adr/ADR_0002_api_rest_drf_openapi.md)) |
| Base de datos | PostgreSQL 16 | Consistencia inmediata, bloqueo de filas e índice único parcial ("una solicitud activa por turno") |
| Servidor | Gunicorn detrás de Nginx | Nginx termina TLS, genera `X-Request-ID` y balancea 1–2 réplicas |
| Empaquetado | Docker / Docker Compose | Mismo artefacto en local, CI y EC2; imagen sin root ni pip |
| Nube | AWS Academy: EC2 `t3.small` en `us-east-1`, EBS, SSM Parameter Store | Lo que permite el sandbox. **Sin Kubernetes**: un solo nodo, sin EKS ni roles propios, y un equipo de dos ([ADR §12.4](docs/adr/ADR_0001_reasignacion_de_cupos.md)) |
| Sin mensajería, caché ni gRPC | — | La reasignación es síncrona (alternativa A); la escala de un comedor no lo justifica ([ADR §12.3](docs/adr/ADR_0001_reasignacion_de_cupos.md)) |

## Reglas de negocio

| Desde | Evento | Hacia | Efecto |
|---|---|---|---|
| — | Solicitar, con cupo | `CONFIRMADA` | eventos `SOLICITADA` y `CONFIRMADA` |
| — | Solicitar, sin cupo | `EN_ESPERA` | eventos `SOLICITADA` y `PUESTA_EN_ESPERA` |
| `CONFIRMADA` | Cancelar (titular) | `CANCELADA` | promueve al primero en espera (`CUPO_REASIGNADO`), en la misma transacción |
| `EN_ESPERA` | Cancelar (titular) | `CANCELADA` | sin reasignación |
| `CONFIRMADA` | Retirar (personal) | `ENTREGADA` | crea la entrega (1:1, imposible duplicarla) |
| `EN_ESPERA` | Cerrar turno | `EXPIRADA` | las confirmadas siguen retirables |
| `CANCELADA` / `ENTREGADA` | Repetir cancelar / retirar | sin cambios | **idempotente** |
| `ENTREGADA` / `EXPIRADA` | Cancelar | rechazado (409) | — |

- **Orden de espera:** `ORDER BY solicitada_en, id`; el `id` rompe empates.
- **Volver a pedir** tras cancelar crea una reserva nueva al final de la fila.
- **Turnos cerrados o ya iniciados** (hora de Bogotá) no admiten solicitudes.
- **Solo el titular** cancela su reserva. Una reserva ajena responde 404.

## Inicio rápido (local)

Requisitos: Python 3.12, Docker Desktop, Git. Probado en Windows 10 con Git Bash y PowerShell.

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt          # Linux/macOS: .venv/bin/pip
docker run -d --name mesalibre-postgres -e POSTGRES_DB=mesalibre -e POSTGRES_USER=mesalibre \
  -e POSTGRES_PASSWORD=mesalibre -p 5433:5432 -v mesalibre_pgdata:/var/lib/postgresql/data postgres:16-alpine
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py crear_datos_demo
.venv/Scripts/python manage.py runserver                     # http://127.0.0.1:8000/
```

Stack completo con Nginx: `cp .env.example .env` (completa los valores) y luego
`docker compose up -d --build`, en http://localhost/ (`--scale web=2` para dos réplicas).

Usuarios demo, **solo para desarrollo** (en producción los secretos vienen de SSM):

| Usuario | Contraseña | Rol |
|---|---|---|
| `admin` | `admin123` | Administrador (crea turnos en `/admin/` o con la API) |
| `personal` | `personal123` | Personal (retiros, tablero, cierre) |
| `ana`, `bruno`, `camila` | `demo12345` | Estudiantes |

## Acceso: web y API

- **Web:** `/accounts/login/` → redirige según el rol (`/estudiante/`, `/personal/`, `/admin/`).
- **API** `/api/v1/` (token: `POST /api/v1/auth/token/` con usuario y contraseña;
  luego la cabecera `Authorization: Token <token>`):

| Método y ruta | Rol | Qué hace |
|---|---|---|
| `GET/POST /turnos/` · `GET /turnos/{id}/` | Todos / admin crea | Turnos con conteos calculados |
| `POST /turnos/{id}/solicitudes/` | Estudiante | Solicitar cupo (201; 409 si ya tiene una activa; 422 si el turno está cerrado o iniciado) |
| `GET /reservas/` · `GET /reservas/{id}/` | Estudiante (las propias) | Estado, posición en espera e historial |
| `POST /reservas/{id}/cancelar/` | Estudiante titular | Cancelar (idempotente; reasigna si estaba confirmada) |
| `POST /reservas/{id}/retiro/` | Personal | Registrar el retiro (idempotente) |
| `GET /turnos/{id}/tablero/` · `POST /turnos/{id}/cerrar/` | Personal | Tablero y cierre |
| `GET /healthz` · `GET /readyz` | Público | Vida (con la `version` desplegada) y disponibilidad de la base |

Errores uniformes: `{"codigo": "...", "detalle": "..."}`. Si la base de datos
no responde: `503 servicio_no_disponible` con `Retry-After`.

## Pruebas

```bash
python manage.py test reservas                    # 83 casos (requiere PostgreSQL)
python scripts/generar_reportes_pruebas.py        # suite + cobertura + ficha HTTP en BD migrada y limpia → docs/pruebas/
```

| Nivel | Casos |
|---|---|
| Unitarias, una regla por caso | U01–U30 |
| Integración, concurrencia con hilos, comandos e invariante | I01–I14 |
| API funcional | A01–A11 |
| Contrato OpenAPI estricto (100 % ruta·método·código) | C01–C05 |
| Web | W01–W09 |
| Observabilidad | O01–O06 |
| Seguridad | S01–S05 |
| Arquitectura | M01–M03 |

## Despliegue en AWS Academy

Región `us-east-1`. Todo se opera desde Git Bash en Windows (o Linux/macOS)
con AWS CLI v1 o v2. Las credenciales temporales del Learner Lab van **solo**
en un perfil local, nunca en el repositorio.

```bash
aws configure --profile mesalibre-lab && export AWS_PROFILE=mesalibre-lab
bash deploy/aws/aprovisionar.sh       # SG, EC2 t3.small (IMDSv2, EBS cifrado), secretos en SSM (idempotente)
ESCALA=2 bash deploy/aws/desplegar.sh # copia limpia del commit, build, Compose, verificación externa
bash deploy/aws/verificar.sh          # evidencia saneada (seguridad, permisos, persistencia)
```

**Permisos del sandbox** (rol del Learner Lab):
- no hay `iam:PassRole`: la EC2 no tiene rol, y los secretos de SSM se leen
  en el equipo del operador y viajan por stdin;
- solo se permiten volúmenes gp2/standard de hasta 35 GB e instancias de
  hasta `*.medium`.

Si la `vockey` del sandbox no coincide con el `.pem`, se usa una llave propia
([DESPLIEGUE_AWS.md §2](docs/DESPLIEGUE_AWS.md)).

**Consumo de recursos:**
- EC2 `t3.small` para la aplicación (2 vCPU, 2 GB) y, solo para el ensayo de
  carga, una `t3.micro`;
- EBS gp2 de 16 + 10 GB;
- 2 parámetros SSM.

El costo estimado es menor de 1 USD en total (unos 0,10 USD por sesión de
3 h; [ADR §13](docs/adr/ADR_0001_reasignacion_de_cupos.md)). Medido: a
40 op/s la aplicación usa unos 60 % de un vCPU y 130 MiB por réplica
([escalamiento](docs/escalamiento/README.md)).

**CI/CD** ([ci.yml](.github/workflows/ci.yml)):
1. Gitleaks, Ruff, Bandit y pip-audit;
2. pruebas con PostgreSQL y cobertura de al menos 90 %;
3. ficha por HTTP;
4. imagen, Trivy y SBOM;
5. en `main` y en las etiquetas `v*`, publicación en GHCR con el digest.

[deploy.yml](.github/workflows/deploy.yml) despliega esa imagen de forma manual.

## Carga, operación y retiro

```bash
bash deploy/aws/generador.sh && bash carga/ejecutar_ensayo.sh   # ensayo k6: 2 niveles × 2 capacidades
bash ops/fallo_controlado.sh replica|bd|reinicio                # fallo inducido con sonda externa
bash ops/respaldo.sh                                            # pg_dump + restauración verificada
ssh ec2-user@<IP> 'sudo bash /opt/mesalibre/current/ops/instalar_alerta.sh'   # alerta de SLO cada 5 min
bash deploy/aws/retirar.sh                                      # retira TODO y verifica 0 recursos
```

## Estructura

```
mesalibre/          configuración, sondas de salud, observabilidad (request_id, logs JSON)
reservas/           dominio (services.py), modelos, vistas, API (api/), comandos, pruebas (tests/)
templates/ nginx/   plantillas web · Nginx de desarrollo y de producción (TLS)
deploy/             aws/ (aprovisionar, desplegar, verificar, retirar, generador) · deploy.sh (en la EC2)
ops/                sonda, SLI y alerta, fallo controlado, respaldo
carga/              escenario k6 y orquestación del ensayo
scripts/            ficha por la API, integración HTTP, generación de reportes
docs/               ADR, API, pruebas, despliegue, escalamiento, operación, seguridad, IA, sustentación
```

El archivo `ADR_0001_Reasignacion_de_cupos.docx` es el borrador 0.1 histórico.
La fuente vigente es el Markdown v1.1.
