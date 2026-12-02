# Registro de uso de IA (RA10)

## 1. Qué se usó y para qué

| Campo | Valor |
|---|---|
| Herramienta | **Claude Code** (Anthropic), modelo Claude Opus 5.5, como extensión de VS Code con acceso al repositorio y a una terminal local |
| Periodo | 1–2 de diciembre de 2026 (Fases 0 a 6), sobre el código que el equipo ya había construido |
| Uso principal | Plantear, estructurar y automatizar las **capas de ingeniería de operación e infraestructura**: CI/CD, despliegue en AWS Academy, escalamiento, observabilidad, operación y seguridad. Sobre el código existente: **verificar y contrastar** las decisiones del equipo frente a los requisitos y ampliar el dominio, la API y las pruebas |
| Quién decidió | **El equipo**: las decisiones de negocio y de arquitectura (reserva por turno con lista de espera, alternativa A de reasignación en la misma transacción, reglas 7.3, Django + PostgreSQL + Nginx + Docker Compose en EC2, DRF + drf-spectacular, flujo de Git con un PR por fase, licencia y criterios de evaluación). La IA las contrastó con el enunciado y presentó observaciones y opciones; las decisiones están registradas en los ADR |
| Quién integró | **El equipo**: revisó cada rama, hizo `push`, abrió los PR, comprobó el CI y fusionó. La IA nunca hizo `push` ni fusionó en `main` |

### 1.1 Punto de partida construido por el equipo (antes de usar la IA)

Estado del repositorio en el commit `46852eb`, antes de la primera sesión con
Claude Code:

| Área | Qué ya existía (hecho por el equipo) |
|---|---|
| Arquitectura | Decisión de reasignar en la misma transacción bajo bloqueo del turno, modelo de datos e invariante, borrador del ADR 0001 (`ADR_0001_Reasignacion_de_cupos.docx`, v0.1) |
| Frontend | Plantillas web por rol en `templates/`: estudiante (panel, detalle de la reserva), personal (turnos, tablero), inicio de sesión y personalización del admin |
| Backend | Django con `reservas/models.py` (turnos, reservas, entregas, bitácora `EventoReserva`, índice único parcial), `reservas/services.py` (solicitar, cancelar con reasignación bajo `SELECT … FOR UPDATE`, retiro idempotente), vistas HTML, admin y comandos de datos demo y de ensayo |
| Nginx | `nginx/nginx.conf` como balanceador delante de las réplicas de `web` |
| Contenedores y despliegue | `Dockerfile`, `docker-compose.yml` (db, migrate, web, nginx, con `--scale web=2`) y `deploy/deploy.sh` con lectura de SSM; un despliegue manual previo en EC2 |
| Pruebas | 17 pruebas iniciales: unitarias del dominio, integración del caso de la ficha y vistas web |

### 1.2 Dónde aportó Claude Code

**Aporte principal: capas de operación e infraestructura**, planteadas,
estructuradas y automatizadas con la herramienta:

| Área | Qué se construyó | Dónde |
|---|---|---|
| CI/CD | Workflows de GitHub Actions: Gitleaks, Ruff, Bandit, pip-audit, pruebas con PostgreSQL y cobertura, ficha por HTTP, imagen, Trivy, SBOM CycloneDX y publicación en GHCR con digest; despliegue manual por workflow | `.github/workflows/` |
| Despliegue automatizado en AWS Academy | Aprovisionamiento idempotente, despliegue de una copia limpia del commit, secretos en SSM Parameter Store entregados por stdin, *hardening* (IMDSv2, EBS cifrado, imagen sin root ni pip, TLS, cabeceras), verificación y retiro de recursos | `deploy/aws/*.sh`, `deploy/deploy.sh`, `docker-compose.prod.yml`, `nginx/nginx.prod.conf` |
| Escalamiento y rendimiento | Escenario k6 de modelo abierto, comparación de 1 frente a 2 réplicas, medición de CPU y latencias, verificación de la invariante en el historial | `carga/`, `reservas/invariante.py`, `docs/escalamiento/` |
| Observabilidad, operación y seguridad | Logs JSON con `X-Request-ID`, degradación controlada con `503`, experimentos de fallo controlado, SLI y alerta, respaldo con restauración verificada, modelo STRIDE y triage de Trivy | `mesalibre/observabilidad.py`, `ops/`, `docs/operacion/`, `docs/seguridad/` |

**Sobre el código base existente** (frontend, backend, Nginx, Docker y pruebas
previas), la IA actuó sobre todo de estas formas:
- verificó las decisiones del equipo frente a los requisitos;
- extendió las reglas de dominio de la sección 7.3 del ADR: cierre de turno con
  `EXPIRADA`, cancelación solo por el titular, bloqueo de turnos iniciados;
- expuso la API `/api/v1/` con su contrato OpenAPI;
- amplió la suite de pruebas: concurrencia con hilos, contrato, arquitectura,
  observabilidad y seguridad, hasta llegar a 83 casos;
- pasó el ADR del borrador `.docx` a Markdown versionado, con diagramas como
  código.

Las líneas de coautoría automáticas se desactivaron por decisión del equipo:
los commits salen a nombre de un integrante. **Este documento es la
declaración de la asistencia**; no la reemplaza ni la oculta.

## 2. Contexto protegido

| Riesgo | Control aplicado |
|---|---|
| Secretos en el repositorio | Regla del proyecto: ningún `.env`, `.pem` ni credencial versionados. Gitleaks sobre todo el historial (0 hallazgos) y en cada PR |
| Credenciales de AWS | Las credenciales **temporales** del Learner Lab (unas 3 h) se pegaron en la sesión del asistente. La IA las guardó **solo** en `~/.aws/credentials` y nunca en archivos del repositorio ni en la bitácora. **Lección:** es mejor que el operador ejecute `aws configure` él mismo y no pegue credenciales en el chat; así lo indica la [guía de despliegue](../DESPLIEGUE_AWS.md) |
| Datos personales | Solo estudiantes ficticios (Ana, Bruno, Camila y usuarios de carga generados). La evidencia publicada reemplaza las IP públicas, los ID de cuenta y los usuarios del laboratorio por marcadores |
| Llaves SSH | La llave del sandbox, y la propia creada en la Fase 5b, viven solo en `~/.ssh` del operador con permisos restringidos |

## 3. Evaluación independiente: dónde se equivocó la IA y cómo se detectó

Nada de lo producido se aceptó por ser "de la IA": cada resultado se verificó
con pruebas automáticas, el CI, la ejecución real o la medición. Estos son los
errores reales de la IA, o de su primera propuesta, y el mecanismo que los
detectó:

| # | Error de la IA | Lo detectó | Corrección |
|---|---|---|---|
| 1 | Fusionó ramas localmente en `main`, saltándose el flujo de PR | **Revisión humana** del equipo | Se restauró `main` y se adoptó un PR por fase |
| 2 | Citó una versión inexistente de una acción de CI (`trivy-action@0.28.0`) | **CI rojo** en GitHub | `v0.36.0`; se comprobaron todas las referencias con `git ls-remote` |
| 3 | Añadió comandos (`preparar_carga`, `verificar_invariante`) sin pruebas: la cobertura bajó al 88 % | **Umbral de cobertura del CI** (90 %) | Pruebas I11–I14; 95 % |
| 4 | El log de acceso perdía el `request_id` (el contexto ya se había limpiado) | **Prueba O03**, escrita antes del commit | El id viaja explícito en el registro |
| 5 | El contrato OpenAPI tenía un campo `null` no declarado, el endpoint del token figuraba como si exigiera autenticación, y un id no numérico provocaba un 500 | **Pruebas de contrato estrictas** (C03, C04) | Esquema corregido y `lookup_value_regex` |
| 6 | Los scripts de operación usaban `docker compose` en la EC2, que no funciona sin los secretos (que no se guardan en disco a propósito) | **Ejecución real** contra el sandbox | Los scripts usan `docker` directamente |
| 7 | Para quitar CVE de `pip`, propuso actualizarlo, lo que trajo otra CVE HIGH en el setuptools que pip incluye | **Re-escaneo con Trivy** | Se retira pip de la imagen final |
| 8 | El primer SLI de latencia marcaba incumplimiento por el login (PBKDF2 es lento a propósito) | **Análisis de los datos** del log de Nginx | Las rutas de emisión de credenciales quedan fuera del SLI de latencia (documentado) |
| 9 | Desplegó un commit viejo porque había cambios sin commit (`git archive` empaqueta un commit) | **Verificación externa** tras el despliegue | Regla: hacer commit antes de desplegar |
| 10 | El comando `ensayo_escalamiento` dejaba conexiones a PostgreSQL abiertas | **Prueba I10** (la base de pruebas no se podía borrar) | `connection.close()` por hilo |

## 4. Experimento comparado: lo que la IA predijo frente a lo medido

La decisión de arquitectura es del equipo (borrador 0.1). Al pasarla a la
v1.0, la IA redactó la tabla de lo **previsto** antes de medir, y la Fase 5a
lo contrastó ([§16](../adr/ADR_0001_reasignacion_de_cupos.md)):

| Predicción asistida | Medido | ¿Acertó? |
|---|---|---|
| La alternativa A cumple el SLO de 300 ms con la demanda nominal | p95 42/39 ms a 40 op/s | ✅ |
| 0 violaciones de la invariante bajo carga | Máximo 30 ≤ 30 en 16 turnos, 571 reasignaciones | ✅ |
| 2 réplicas mejoran las lecturas (no las escrituras, por el bloqueo) | **No mejoró nada** (81,7 frente a 90,3 op/s): el límite era la CPU de la única EC2 | ❌ La predicción fue incorrecta; la medición la corrigió y el ADR se actualizó |
| El bloqueo por turno sería el cuello de botella de las escrituras | Las escrituras no fueron más lentas que las lecturas | ❌ Corregido con datos |

Conclusión del equipo:
- La arquitectura, el frontend, el backend base, Nginx, Docker y las primeras
  pruebas ya estaban construidos por el equipo.
- La IA aportó sobre todo en dos frentes: verificar esas decisiones frente a
  los requisitos, y construir las capas de CI/CD, despliegue en AWS,
  escalamiento, observabilidad, operación y seguridad.
- En esas capas, sus afirmaciones sobre rendimiento y sobre detalles externos
  (versiones, permisos del sandbox) **necesitaron verificación** en todos los
  casos.

Lo que sostiene cada conclusión del proyecto es la evidencia medida, no la
propuesta.

## 5. Comprensión demostrada

- La [guía de sustentación](../SUSTENTACION.md) reparte los temas entre los dos
  integrantes e incluye preguntas probables y "cambios pequeños" practicables
  en vivo, por ejemplo: ajustar el límite de intentos, añadir un estado al
  tablero o cambiar el umbral del SLI.
- Cada integrante debe poder explicar, sin la herramienta:
  - por qué `SELECT … FOR UPDATE` sobre el turno impide la doble asignación;
  - qué detecta cada prueba de concurrencia;
  - cómo se reconstruye la invariante desde la bitácora;
  - qué hace cada script de `deploy/` y `ops/`.
