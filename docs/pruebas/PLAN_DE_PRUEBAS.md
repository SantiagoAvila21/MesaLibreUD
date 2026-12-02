# Plan de pruebas — MesaLibreUD

| Campo | Valor |
|---|---|
| Proyecto | Reservas de almuerzos del comedor universitario (Grupo 5) |
| Autores | Santiago Avila Gomez · Santiago Sánchez Moya |
| Versión del plan | 1.2 (2 de diciembre de 2026): observabilidad (O) y seguridad (S) de la Fase 5b; arquitectura (M) de la Fase 6 |
| Decisión evaluada | [ADR 0001](../adr/ADR_0001_reasignacion_de_cupos.md): reasignación en la misma transacción, bajo bloqueo del turno |
| Contrato evaluado | [`docs/api/openapi.yaml`](../api/openapi.yaml) ([ADR 0002](../adr/ADR_0002_api_rest_drf_openapi.md)) |

## Dónde están los resultados

| Reporte | Contenido | Se genera con |
|---|---|---|
| [`reportes/INFORME_PRUEBAS.md`](reportes/INFORME_PRUEBAS.md) | Para **cada caso**: ID, requisito, datos de entrada, resultado esperado, **resultado obtenido**, estado, duración y **commit de Git evaluado** | `python scripts/generar_reportes_pruebas.py` |
| [`reportes/informe_pruebas.json`](reportes/informe_pruebas.json) | Lo mismo en JSON (procesable) | ídem |
| [`reportes/COBERTURA.md`](reportes/COBERTURA.md) | Cobertura de líneas por archivo | ídem |
| [`evidencias/integracion/RESUMEN.md`](evidencias/integracion/RESUMEN.md) | Ficha por HTTP real sobre **BD migrada** y **BD limpia**, comparadas | `python scripts/integracion_ficha.py` (también lo invoca el anterior) |
| [`evidencias/integracion/migrada/evidencia.md`](evidencias/integracion/migrada/evidencia.md) · [`limpia/evidencia.md`](evidencias/integracion/limpia/evidencia.md) | Entrada, cada petición y respuesta HTTP, consulta SQL y su resultado, migraciones aplicadas | ídem |

La tabla caso por caso (requisito, entrada, esperado y obtenido) se genera a
partir de los propios casos de prueba. Por eso no puede desalinearse del
código: cada prueba declara en su docstring `Requisito:`, `Entrada:` y
`Esperado:`, y registra lo obtenido con `self.obtenido(...)`.

## 1. Objetivo y alcance

Verificar que el sistema cumple las reglas de negocio del enunciado y del
ADR 0001, y que la API cumple su contrato. En concreto:

- Reserva por turno con cupos.
- Una sola solicitud activa por estudiante y turno.
- Lista de espera FIFO con desempate documentado.
- Reasignación segura ante reintentos y concurrencia.
- Retiros idempotentes.
- Cierre del turno.
- Tablero del personal.
- La invariante `entregas + pendientes de retiro ≤ cupos del turno`.

**Fuera de este plan** (fases siguientes): pruebas de carga y escalamiento
(Fase 5a), fallos controlados y recuperación (Fase 5b), y escaneos de
seguridad y SBOM (Fases 4 y 5b).

## 2. Requisitos verificados

| ID | Requisito | Fuente |
|---|---|---|
| R01 | Si hay cupo libre en el turno, la solicitud se confirma | Enunciado; ADR §7.1 |
| R02 | Sin cupo, la solicitud entra a la lista de espera, con su posición | Enunciado; ADR §7.1 |
| R03 | Una sola solicitud activa por estudiante y turno | Enunciado; ADR §8 |
| R04 | El estudiante consulta el estado, la posición y el historial de su solicitud | Enunciado; ADR §2 |
| R05 | Cancelar una confirmada reasigna el cupo al primero en espera (misma transacción) | Enunciado; ADR §4–5 |
| R06 | Desempate de la espera: primero `solicitada_en`, luego el `id` de reserva | Enunciado; ADR §7.2 |
| R07 | Repetir una cancelación no reasigna dos veces (idempotencia) | Enunciado; ADR §7.1 |
| R08 | El retiro de una confirmada registra la entrega; repetirlo no suma entregas | Enunciado; ADR §7.1 |
| R09 | El tablero muestra entregas, pendientes, cupos libres, espera y reasignaciones | Enunciado; ADR §8.1 |
| R10 | Invariante: entregas + pendientes ≤ cupos, en todo momento | Enunciado; ADR §1 |
| R11 | Al cerrar el turno, la espera pasa a `EXPIRADA`; las confirmadas siguen retirables; el cierre es idempotente | ADR §7.3 |
| R12 | Solo el titular cancela, y antes del retiro; no se cancela una `ENTREGADA` ni una `EXPIRADA` | ADR §7.3 |
| R13 | Volver a pedir tras cancelar crea una reserva nueva al final de la fila | ADR §7.3 |
| R14 | No se aceptan solicitudes en turnos cerrados o ya iniciados (hora de Bogotá) | ADR §7.3 |
| R15 | Control de acceso por rol; reservas ajenas invisibles; sin redirección abierta | ADR §2, §10 |
| R16 | La API cumple `openapi.yaml`: rutas, esquemas, códigos y errores `{codigo, detalle}` | ADR §10; ADR 0002 |
| R17 | Sondas de salud `/healthz` y `/readyz` | ADR §10 |
| R18 | Cada petición es trazable: `X-Request-ID` propagado, log JSON con ruta, estado, duración y usuario, sin secretos; eventos de dominio en el log | RA8; [operación](../operacion/README.md) |
| R19 | Degradación controlada: sin base de datos, `/readyz` y la API responden 503 (con `Retry-After`) y `/healthz` 200 | RA8 |
| R20 | Amenazas STRIDE mitigadas: fuerza bruta, CSRF, inyección SQL, divulgación en errores, cabeceras del navegador | RA9; [modelo de amenazas](../seguridad/MODELO_AMENAZAS.md) |
| R21 | Límites entre capas: el dominio no depende de HTTP y solo `services.py` escribe estados, entregas y eventos | RA4; ADR §8.2 |

## 3. Estrategia por nivel

| Nivel | Prefijo | Archivo | Qué verifica | Técnica |
|---|---|---|---|---|
| Unitarias | U01–U30 | `reservas/tests/test_unitarias.py` | Una regla de dominio por caso (`services.py`) | `TestCase` (cada caso corre en una transacción que se revierte); datos de 1–5 estudiantes calculables a mano; caso habitual + casos límite |
| Integración | I01–I02 | `test_integracion.py` | Ficha por la API `/api/v1/` y en el dominio, verificada con SQL | `APIClient` sobre la base migrada + `scripts/sql/verificar_ficha.sql` |
| Integración concurrente | I03–I07 | `test_concurrencia.py` | Bloqueo `FOR UPDATE` real: carreras de solicitudes, cancelaciones y retiros | `TransactionTestCase` + hilos con conexiones propias + barrera de arranque |
| Integración de comandos | I08–I14 | `test_comandos.py` | Datos demo, ensayo de carga y verificación de la invariante (incluida la detección de violaciones en el estado final y en el historial) | `call_command` |
| Integración HTTP real | — | `scripts/integracion_ficha.py` | Ficha contra `runserver` en **BD migrada** y en **BD limpia** | HTTP real (urllib) + SQL con psycopg; evidencia en `evidencias/` |
| API funcional | A01–A11 | `test_api.py` | Autenticación, roles, códigos de negocio (409/422/404), cierre, salud | `APIClient` con token |
| Contrato | C01–C05 | `test_contrato.py` | Respuestas frente a `openapi.yaml` | `jsonschema` en modo estricto (sin campos no documentados) + cobertura del 100 % de las combinaciones ruta·método·código |
| Web | W01–W09 | `test_vistas_web.py` | Vistas HTML, acceso por rol, redirección segura | `django.test.Client` |
| Observabilidad | O01–O06 | `test_observabilidad.py` | `X-Request-ID`, línea de acceso JSON sin secretos, eventos de dominio tras confirmar, 503 sin base | `assertLogs` + el formateador JSON real; `mock` de la conexión |
| Arquitectura | M01–M03 | `test_arquitectura.py` | Dirección de dependencias y escrituras solo desde el dominio | Análisis del código fuente con `ast` (`SimpleTestCase`, sin base de datos) |
| Seguridad | S01–S05 | `test_seguridad.py` | Amenazas del modelo STRIDE probadas | `APIClient`, `Client(enforce_csrf_checks=True)` |

**Base de datos.** Todas las pruebas usan **PostgreSQL 16**, no SQLite,
porque las reglas dependen de `SELECT … FOR UPDATE` y del índice único
parcial. Django crea la base `test_mesalibre` aplicando **todas las
migraciones** del proyecto y la elimina al terminar.

## 4. Matriz de trazabilidad: requisito → casos

| Requisito | Casos |
|---|---|
| R01 | U01, U02, I01, I03, I08, A08, W01 |
| R02 | U02, U03, U04, I01, I03 |
| R03 | U05, I04, A04 |
| R04 | A07, W02 |
| R05 | U06, U09, U10, I01, I02 |
| R06 | U04, U07, U08 |
| R07 | U11, I01, I02, I05 |
| R08 | U13, U14, U15, U22, I01, I02, I06, W06 |
| R09 | U30, I01, A09, W06, W09 |
| R10 | U12, U29, I01, I02, I03, I07, I09, I10, I11, I12, I13, I14 |
| R11 | U19, U20, U21, U22, U23, A10, W07 |
| R12 | U16, U17, U18, U23, A06, W01, W03 |
| R13 | U24 |
| R14 | U25, U26, U27, U28, I08, I09, A05, A10 |
| R15 | A01, A02, A03, A06, I11, W03, W04, W05, W08 |
| R16 | C01, C02, C03, C04, C05, A02 |
| R17 | A11, O05 |
| R18 | O01, O02, O03, O04 |
| R19 | O05, O06 |
| R20 | S01, S02, S03, S04, S05, O02 (más A02, A03, A06, W03, W08) |
| R21 | M01, M02, M03 |

### Casos exigidos por el enunciado

| Exigencia | Caso(s) |
|---|---|
| Asignación al primero en espera | U06 |
| Desempate por hora **e** id de reserva | U07 (gana la hora aunque el id sea mayor), U08 (misma hora → id menor) |
| Cancelación con lista vacía | U09 |
| Cierre de turno: espera → `EXPIRADA` | U19, U20, U21 |
| Reingreso al final de la fila | U24 |
| Bloqueo de turnos pasados | U25, U26 (límite: −1 min bloquea, +2 min admite) |
| Cancelación ajena | U17, A06, W03 |
| Idempotencia de retiro | U14, I06 (concurrente) |
| Ficha por la API + SQL, en BD migrada y BD limpia | I01 + `scripts/integracion_ficha.py` |
| Contrato: rutas, esquemas, 200/201/400/401/403/404/409/422/429, `{codigo, detalle}` | C01–C05 |

## 5. Caso de la ficha (integración)

**Entrada.**
1. Turno de 2 almuerzos.
2. Ana, Bruno y Camila solicitan, en ese orden.
3. Se cancela la reserva de Ana, y se repite la cancelación.
4. Se registra dos veces el retiro de Bruno.
5. Se consulta el tablero.

| Verificación | Esperado |
|---|---|
| Códigos HTTP (3 solicitudes, 2 cancelaciones, 2 retiros) | 201, 201, 201, 200, 200, 200, 200 |
| Estados al solicitar | Ana y Bruno `CONFIRMADA`; Camila `EN_ESPERA` |
| Historial de Camila | último evento `CUPO_REASIGNADO`, con `reserva_relacionada` = reserva de Ana |
| Tablero | 1 entregado · 1 pendiente de retiro · 0 cupos libres · 0 en espera · 1 reasignación · invariante cumplida |
| SQL (`scripts/sql/verificar_ficha.sql`) | reasignaciones = 1 · entregas = 1 · pendientes = 1 · en_espera = 0 · libres = 0 · Camila = `CONFIRMADA` |

**Dónde se ejecuta.**

| Ejecución | Base de datos |
|---|---|
| I01, dentro de la suite | `test_mesalibre`, creada con las migraciones |
| `scripts/integracion_ficha.py --modo migrada` | Base de desarrollo tras `migrate`; puede tener datos previos |
| `scripts/integracion_ficha.py --modo limpia` | Base **nueva**, creada solo con las migraciones y los usuarios demo; se elimina al terminar |

El script compara los resultados de ambos modos: deben ser idénticos. El
resultado obtenido está en
[`evidencias/integracion/RESUMEN.md`](evidencias/integracion/RESUMEN.md).

## 6. Criterios de aceptación

- 100 % de los casos en estado OK, con el árbol limpio y el commit citado en el informe.
- Ficha por HTTP: `OK` en ambos modos y "Mismo resultado en ambos modos: sí".
- Contrato:
  - 0 combinaciones ruta·método·código documentadas sin ejercitar;
  - 0 errores de esquema en modo estricto;
  - ninguna respuesta 5xx en los casos de borde.
- Cobertura de líneas ≥ 90 % en `reservas/services.py` y `reservas/api/`.

## 7. Defectos encontrados por estas pruebas (y corregidos)

| Defecto | Detectado por | Corrección |
|---|---|---|
| `historial[].reserva_relacionada` documentado como entero obligatorio, pero la API devolvía `null` | C03 (validación estricta del esquema) | `allow_null=True` y contrato regenerado (`920f3bb`) |
| `POST /auth/token/` figuraba como si exigiera autenticación y sin 400/429 documentados | C03 (cobertura del contrato) | `auth=[]` y respuestas 400/429 (`920f3bb`) |
| `/api/v1/turnos/abc/solicitudes/` provocaba un 500 (`int(pk)`) | C04 (casos de borde) | `lookup_value_regex = \d+` → 404 (`920f3bb`) |
| `ensayo_escalamiento` dejaba conexiones abiertas en PostgreSQL | I10 (la BD de pruebas no se podía eliminar) | `connection.close()` en cada hilo (`564c65a`) |

## 8. Cómo ejecutar

Requisitos: Docker con el PostgreSQL de desarrollo en el puerto 5433 (ver el
README), y Python 3.12 con `pip install -r requirements-dev.txt`.

```bash
python manage.py test reservas                     # suite completa (≈ 4–5 min)
python manage.py test reservas.tests.test_contrato # un solo nivel
python scripts/integracion_ficha.py                # ficha HTTP: BD migrada + BD limpia
python scripts/generar_reportes_pruebas.py         # todo + regenera los reportes versionados
```

Para que el informe cite un commit exacto, generar los reportes con el árbol
limpio y versionarlos en el commit siguiente.
