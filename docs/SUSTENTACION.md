# Guía de sustentación — MesaLibreUD (Grupo 5)

Equipo: **Santiago Avila Gomez (SA)** · **Santiago Sánchez Moya (SS)**.
Criterios: RA1–RA10 del proyecto integrador (libro del curso, módulo 12).
Versión entregada: la etiqueta `v1.0.0` sobre `main`. El CI publica la imagen
`ghcr.io/<owner>/mesalibreud:v1.0.0` y su **digest** en el resumen del job.

## 1. Matriz resultado de aprendizaje → evidencia

| RA | Qué pide | Evidencia en el repositorio | Qué mostrar en vivo |
|---|---|---|---|
| **RA1** Analizar problema y restricciones | Actores, alcance, supuestos y riesgos | [ADR 0001](adr/ADR_0001_reasignacion_de_cupos.md) §1 (problema y tres propiedades), §2 (usuarios), §3 (restricciones), §6.2 (riesgos), §17 (supuestos) | La invariante y las tres propiedades; las restricciones del sandbox (sin PassRole, gp2, ≤ medium) |
| **RA2** Priorizar atributos de calidad | Tres escenarios medibles y tabla de compromisos | ADR 0001 **§3.1** (E1 corrección, E2 rendimiento, E3 recuperabilidad, con resultado medido) y su tabla de compromisos; [escalamiento](escalamiento/README.md) | Por qué la corrección va primero y qué costó (A serializa las escrituras de un turno; medido: no penaliza) |
| **RA3** Comunicar arquitectura | C4 de contexto y contenedores, UML selectivo, ADR | ADR 0001 §9 (C4 L1 y L2, secuencia de cancelar con reasignación, contraste con B, despliegue AWS) en Mermaid + [PNG](adr/img/); [ADR 0002](adr/ADR_0002_api_rest_drf_openapi.md) | El diagrama de secuencia frente al código de `cancelar_reserva` |
| **RA4** Diseñar modularidad | Límites, puertos, dependencias y prueba de arquitectura | Capas HTTP → `services.py` → `models.py` (ADR §8.2); **pruebas M01–M03** (`reservas/tests/test_arquitectura.py`): el dominio no importa HTTP y solo `services.py` escribe estados | Romper una regla en vivo, por ejemplo asignar `reserva.estado` en una vista: M02 falla |
| **RA5** Integrar datos y servicios | Contrato API, migración, idempotencia, prueba de integración | [`openapi.yaml`](api/openapi.yaml) y C01–C05 (100 % de ruta·método·código); migraciones `0001`–`0002`; índice único parcial; idempotencia U11/U14/I05/I06; [ficha por HTTP en BD migrada y limpia](pruebas/evidencias/integracion/RESUMEN.md) | `/api/docs/`; la ficha contra la URL pública (`scripts/ficha_api.sh`) |
| **RA6** Construir y validar | Incremento vertical, suite y reporte de calidad | [Plan de pruebas](pruebas/PLAN_DE_PRUEBAS.md) (R01–R21); [informe](pruebas/reportes/INFORME_PRUEBAS.md): **83/83** con commit; [cobertura](pruebas/reportes/COBERTURA.md) 96 %; concurrencia real con hilos (I03–I07) | `python manage.py test reservas`; leer un caso del informe (requisito, entrada, esperado, obtenido) |
| **RA7** Entregar y operar | Canalización, imagen, manifiestos y despliegue reproducible | [`ci.yml`](../.github/workflows/ci.yml) (Gitleaks, Ruff, Bandit, pip-audit, pruebas, imagen, Trivy, SBOM, GHCR con digest); [`deploy.yml`](../.github/workflows/deploy.yml); `Dockerfile` sin root ni pip; `docker-compose*.yml`; [despliegue AWS](DESPLIEGUE_AWS.md); [clon limpio](despliegue/CLON_LIMPIO.md) | `aprovisionar.sh` + `desplegar.sh`; `/healthz` devuelve la `version` = commit |
| **RA8** Observar confiabilidad | SLI/SLO, panel, trazas y experimento de fallo | [Operación](operacion/README.md): SLI/SLO, `X-Request-ID` en Nginx y en logs JSON, SLI por minuto (`ops/sli.py`), **alerta** por systemd, 3 experimentos de fallo, respaldo restaurado; pruebas O01–O06. Sin panel ni OpenTelemetry: **deuda D3** | Fallo inducido (§3 de esta guía) |
| **RA9** Diseñar seguridad | Modelo de amenazas, SBOM, escaneos y triage | [Modelo STRIDE](seguridad/MODELO_AMENAZAS.md) (20 amenazas, control y evidencia); [análisis](seguridad/ANALISIS.md) con el triage de Trivy (libzstd y pip corregidos, el resto sin corrección aceptado); [SBOM](seguridad/sbom-imagen.cdx.json); pruebas S01–S05 | S01 (429 por fuerza bruta) o S02 (CSRF) en vivo |
| **RA10** Usar IA responsablemente | Registro, evaluación comparada, revisión y defensa | [Registro de uso de IA](IA/REGISTRO_USO_IA.md): qué hizo la IA y qué decidió el equipo, contexto protegido, **10 errores de la IA y cómo se detectaron**, predicciones frente a mediciones | Un error real (por ejemplo, la predicción de las 2 réplicas) y cómo lo corrigió la medición |

Transversal: [deuda técnica](DEUDA_TECNICA.md) (D1–D12, con riesgo,
responsable y fecha) · [licencia](../LICENSE) · [atribuciones](ATRIBUCIONES.md).

## 2. Guion de 15 minutos

| Min | Bloque | Quién | Contenido |
|---|---|---|---|
| 0–2 | Problema y decisión | SA | La invariante; A frente a B (tabla §4.3 del ADR); por qué A: corrección por construcción, sin worker; criterio de reversión no cumplido (medido) |
| 2–6 | Recorrido funcional | SS | En la web: Ana, Bruno y Camila (turno de 2) → cancelar Ana → Camila `CONFIRMADA` con historial `CUPO_REASIGNADO`. Retiro de Bruno dos veces → tablero 1/1/0/0. Luego la ficha por la API con `ficha_api.sh` |
| 6–9 | Fallo inducido y diagnóstico | SA | `docker stop mesalibre-db-1` → `/readyz` 503, la API 503 con `Retry-After`, `/healthz` 200 → buscar el `request_id` del 503 en el log JSON → `docker start` → recuperación sola → `sli.py --alertar` muestra la ALERTA |
| 9–11 | Control de seguridad | SS | S01 (fuerza bruta → 429) o un IDOR: Bruno intenta cancelar la reserva de Ana → 404. Gitleaks en el CI; el triage de Trivy (por qué se quitó pip) |
| 11–13 | Resultado de la IA | SA | Qué se delegó y qué se decidió; la tabla de errores detectados; "2 réplicas no mejoraron": la predicción falló y la medición mandó |
| 13–15 | Deuda reconocida | SS | D1 (una sola EC2), D2 (respaldo en el mismo volumen), D3 (sin trazas ni panel): riesgo y fecha |

## 3. Preparación antes de la defensa (unos 15 minutos)

```bash
# 0. Iniciar el Learner Lab y configurar credenciales en un perfil local (nunca en el repo)
aws configure --profile mesalibre-lab && export AWS_PROFILE=mesalibre-lab
# Si la vockey del sandbox nuevo no coincide con el .pem: crear una llave propia (DESPLIEGUE_AWS.md §2)
bash deploy/aws/aprovisionar.sh
ESCALA=2 bash deploy/aws/desplegar.sh
ssh -i <llave> ec2-user@<IP> 'docker exec mesalibre-web-1 python manage.py crear_datos_demo'
ssh -i <llave> ec2-user@<IP> 'sudo bash /opt/mesalibre/current/ops/instalar_alerta.sh'
curl -k https://<IP>/healthz            # {"estado": "ok", "version": "<commit>"}
```

Para el fallo inducido:

```bash
ssh -i <llave> ec2-user@<IP> 'docker stop mesalibre-db-1'
curl -ki https://<IP>/api/v1/turnos/ -H "Authorization: Token <token>"    # 503, Retry-After: 5, X-Request-ID: ...
ssh -i <llave> ec2-user@<IP> 'docker logs mesalibre-web-1 2>&1 | grep <X-Request-ID>'
ssh -i <llave> ec2-user@<IP> 'docker start mesalibre-db-1'
```

Al terminar: `bash deploy/aws/retirar.sh` y captura de la consola vacía.

## 4. Validación del evaluador (desde un clon limpio)

| Paso | Comando | Resultado esperado |
|---|---|---|
| Crear entorno | `python -m venv .venv` · `pip install -r requirements-dev.txt` · PostgreSQL en Docker (README) | — |
| Ejecutar pruebas | `python manage.py test reservas` | `Ran 83 tests ... OK` |
| Construir imagen | `docker build -t mesalibre-web:local .` | Imagen sin root (uid 10001) y sin pip |
| Generar SBOM | `trivy image --format cyclonedx -o sbom.cdx.json mesalibre-web:local` | Unos 105 componentes |
| Desplegar | `docker compose up -d --build` (local) o `deploy/aws/*.sh` (AWS) | `/readyz` → `{"estado": "ok", "bd": "ok"}` |
| Realizar una reserva | Web como `ana`/`demo12345`, o `scripts/ficha_api.sh` | `RESULTADO: OK` |
| Observar su traza | Cabecera `X-Request-ID` de la respuesta → `grep` en el log JSON de `web` y en el de Nginx | Misma petición en los dos logs, con usuario, estado y duración |
| Caso adverso autorizado | `ops/fallo_controlado.sh bd` o detener `db` a mano | 503 controlado y recuperación sola |
| Versión ↔ commit | `curl -k https://<IP>/healthz` → `version`; `cat /opt/mesalibre/current/REVISION` | Igual al commit de la etiqueta |

## 5. Preguntas probables (respuesta corta)

| Pregunta | Respuesta y dónde está |
|---|---|
| ¿Qué impide que dos cancelaciones simultáneas promuevan a dos personas? | `SELECT … FOR UPDATE` sobre la fila del turno: la segunda espera, lee `CANCELADA` y termina sin cambios. Prueba I05 con hilos reales |
| ¿Por qué no un worker (B)? | Ventana con un cupo sin dueño, riesgo de que alguien se salte la fila e idempotencia más difícil; A es más simple y la medición no mostró penalización (ADR §4.3 y §16) |
| ¿Cómo se desempata la espera? | `ORDER BY solicitada_en, id`: el id, monótono, rompe empates de hora (U07, U08) |
| ¿Por qué 2 réplicas no mejoraron? | Ya había saturación de CPU con 1 réplica (129 % de 200 %); una réplica más en la misma máquina no añade CPU |
| ¿Cómo saben que nunca se superó el cupo **en ningún instante**? | `verificar_invariante` reconstruye la ocupación evento a evento desde la bitácora de solo inserción (máximo 30 ≤ 30) |
| ¿Dónde están los secretos? | SSM SecureString → el operador los lee → stdin por SSH → variables del contenedor. Nunca en disco, imagen ni repositorio (Gitleaks 0) |
| ¿Por qué no Kubernetes? | Un nodo, un sandbox sin EKS ni roles propios y un equipo de dos: más costo operativo sin beneficio medible (ADR §12.4) |
| ¿Qué pasa si se reinicia la EC2? | Unos 30 s sin servicio y datos intactos (huella md5 idéntica, `docs/operacion`) |
| ¿Por qué el login queda fuera del SLI de latencia? | PBKDF2 es lento a propósito (unos 0,5 s): medirlo contra 300 ms daría falsas alarmas; sí cuenta para la disponibilidad |
| ¿Qué hizo la IA y qué hicieron ustedes? | `docs/IA/REGISTRO_USO_IA.md`: decisiones, revisión e integración del equipo; 10 errores de la IA detectados por pruebas, CI o medición |

## 6. Cambios pequeños para practicar (el evaluador elige uno al azar)

| Cambio | Dónde | Cómo se comprueba |
|---|---|---|
| Bajar el límite de intentos del token a 10/min | `DRF_THROTTLE_AUTH` en `settings.py` | Ajustar S01 (10 × 400 y luego 429) |
| Mostrar en el tablero el total de cancelaciones | `services.resumen_tablero` y su serializer | Ampliar U30 (`resumen_tablero`) y regenerar `openapi.yaml` (C02 falla si diverge) |
| Cambiar el umbral del SLI a 200 ms | `UMBRAL_S` en `ops/sli.py` | `python ops/sli.py --alertar <log>` |
| Impedir solicitar con menos de 30 min de anticipación | `Turno.admite_solicitudes` | Un caso límite como U26 (−29 min bloquea) |
| Añadir un campo al log de acceso (p. ej., IP real) | `mesalibre/observabilidad.py` | Ajustar O03 |
| Prohibir que el dominio importe `django.contrib.messages` | `IMPORTS_PROHIBIDOS_EN_DOMINIO` en `test_arquitectura.py` | M01 |

## 7. Reparto de estudio sugerido

- **SA:** dominio y ADR (`services.py`, §4–§8, concurrencia I03–I07), despliegue
  (`deploy/`), modularidad (M01–M03), escalamiento.
- **SS:** API y contrato (ADR 0002, C01–C05), pruebas e informe, operación
  (`ops/`, SLI, alerta, fallos), seguridad (STRIDE, S01–S05), registro de IA.

Los dos deben poder hacer la ficha completa y explicar la invariante.
