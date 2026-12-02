# Registro de uso de IA (RA10)

## 1. Qué se usó y para qué

| Campo | Valor |
|---|---|
| Herramienta | **Claude Code** (Anthropic), modelo Claude Opus 5.5, como extensión de VS Code con acceso al repositorio y a una terminal local |
| Periodo | 1–2 de diciembre de 2026 (Fases 0 a 6) |
| Uso | Asistente de implementación. Propuso y escribió código, pruebas, scripts de despliegue y operación, y borradores de documentación. Ejecutó comandos locales y contra el sandbox de AWS con las credenciales que le entregó el equipo |
| Quién decidió | **El equipo**: reglas de negocio 7.3, alternativa A, DRF + drf-spectacular, EC2 nueva desde cero, flujo de Git con un PR por fase, licencia y criterios de evaluación. La IA presentó opciones y recomendaciones; las decisiones están registradas en los ADR |
| Quién integró | **El equipo**: revisó cada rama, hizo `push`, abrió los PR, comprobó el CI y fusionó. La IA nunca hizo `push` ni fusionó en `main` |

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

El ADR 0001 (borrador asistido) **predijo** resultados antes de medir, y la
Fase 5a los contrastó ([§16](../adr/ADR_0001_reasignacion_de_cupos.md)):

| Predicción asistida | Medido | ¿Acertó? |
|---|---|---|
| La alternativa A cumple el SLO de 300 ms con la demanda nominal | p95 42/39 ms a 40 op/s | ✅ |
| 0 violaciones de la invariante bajo carga | Máximo 30 ≤ 30 en 16 turnos, 571 reasignaciones | ✅ |
| 2 réplicas mejoran las lecturas (no las escrituras, por el bloqueo) | **No mejoró nada** (81,7 frente a 90,3 op/s): el límite era la CPU de la única EC2 | ❌ La predicción fue incorrecta; la medición la corrigió y el ADR se actualizó |
| El bloqueo por turno sería el cuello de botella de las escrituras | Las escrituras no fueron más lentas que las lecturas | ❌ Corregido con datos |

Conclusión del equipo: la IA aceleró la implementación y la redacción, pero
sus afirmaciones sobre rendimiento y sobre detalles externos (versiones,
permisos del sandbox) **necesitaron verificación** en todos los casos. La
evidencia medida, y no la propuesta, es lo que sostiene cada conclusión del
proyecto.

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
