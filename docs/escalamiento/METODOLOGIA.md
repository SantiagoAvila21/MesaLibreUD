# Ensayo de escalamiento — metodología (Fase 5a)

Resultados: [RESULTADOS.md](RESULTADOS.md) · datos crudos: [datos/](datos/) ·
decisión evaluada: [ADR 0001 §5.2, §6.2 y §16](../adr/ADR_0001_reasignacion_de_cupos.md).

## 1. Objetivo medible (SLO del ensayo)

| Indicador | Objetivo |
|---|---|
| Latencia p95 de lecturas (`GET`) | **< 300 ms** |
| Latencia p95 de escrituras (solicitar, cancelar, retiro) | **< 300 ms** |
| Tasa de errores (5xx, fallos de red, 4xx inesperados) | **< 1 %** |
| Invariante `entregas + pendientes ≤ cupos` | **0 violaciones**, en el estado final y en **todo** el historial |

Las respuestas `409` (por ejemplo, "ya tienes una solicitud activa") son reglas
de negocio esperadas: se cuentan aparte, no como errores.

## 2. Entorno

| Elemento | Valor |
|---|---|
| Aplicación | EC2 `t3.small` (2 vCPU, 2 GB), Docker Compose: Nginx + Django/Gunicorn (2 workers por réplica) + PostgreSQL 16 en EBS |
| Generador | EC2 `t3.micro` aparte (`deploy/aws/generador.sh`), en la misma VPC, con k6 en Docker: no compite por CPU con la aplicación |
| Red | HTTPS hacia la IP pública de la aplicación (certificado autofirmado, verificación TLS desactivada en k6) |
| Datos | Para cada ejecución, turnos nuevos (`manage.py preparar_carga`): 4 turnos de 30 cupos y 300 estudiantes de carga con token |

## 3. Escenario (`carga/k6/escenario.js`)

- **Modelo abierto** (`constant-arrival-rate`): llegan *N* operaciones por
  segundo, tarde lo que tarde el servidor. Así los niveles son comparables entre
  capacidades, y si el sistema no da abasto aparecen "iteraciones perdidas".
- **Duración:** 2 minutos por ejecución.
- **Proporción lectura/escritura: 80 / 20.**

| Tipo | Operación | Peso |
|---|---|---|
| Lectura | `GET /api/v1/turnos/` (con conteos calculados) | 40 % |
| Lectura | `GET /api/v1/reservas/` (las propias) | 25 % |
| Lectura | `GET /api/v1/turnos/{id}/tablero/` (personal) | 15 % |
| Escritura | Solicitar cupo; si ya tiene reserva: cancelar (70 %) o retiro por el personal (30 %) | 20 % |

Cada usuario virtual usa un estudiante distinto y recuerda su reserva en cada
turno. Con 4 turnos de 30 cupos y 300 estudiantes se forman listas de espera,
y cada cancelación de una reserva confirmada provoca una **reasignación bajo
el bloqueo del turno**, que es justo la operación que evalúa el ADR.

## 4. Diseño: 2 niveles × 2 capacidades

| | 1 réplica de `web` | 2 réplicas de `web` |
|---|---|---|
| **Nivel bajo: 40 op/s** | r1-bajo | r2-bajo |
| **Nivel alto: 110 op/s** | r1-alto | r2-alto |

- **Recurso variado (uno solo):** el número de réplicas de `web` detrás de
  Nginx (`ESCALA=1` o `ESCALA=2`). Se mantienen la EC2, la base, los workers
  por réplica, el escenario y la duración.
- **Calibración de los niveles:** una corrida exploratoria de 30 s con 1 réplica
  midió una capacidad de unas **100 op/s**; a 120 op/s el p95 subía a 2,6 s y
  la CPU de la instancia estaba casi saturada (web ≈ 140 %, db ≈ 40 % de
  200 %). Por eso el nivel bajo (40) queda holgado y el alto (110) queda justo
  por encima de la capacidad de 1 réplica.

## 5. Mediciones por ejecución

| Medida | Fuente |
|---|---|
| op/s logradas, p95 (total, lectura y escritura), mediana, p99, errores, 409, iteraciones perdidas | Resumen de k6 (`datos/<ejecución>.json`) |
| CPU y memoria por contenedor (muestra cada 3 s) | `docker stats` en la EC2 (`datos/<ejecución>.stats.csv`) |
| **Distribución entre réplicas** | Log de Nginx, campo `upstream=` (`datos/<ejecución>.distribucion.txt`) |
| **Invariante en el historial** | `manage.py verificar_invariante --anio 2035` (`datos/<ejecución>.invariante.json`): estado final y máximo de ocupación reconstruido evento a evento desde la bitácora |
| Comprobación funcional posterior | `scripts/ficha_api.sh` contra la URL pública (`datos/ficha_posterior.txt`) |

## 6. Cómo reproducirlo

```bash
bash deploy/aws/aprovisionar.sh && bash deploy/aws/desplegar.sh   # aplicación
bash deploy/aws/generador.sh                                      # EC2 con k6
bash carga/ejecutar_ensayo.sh                                     # 4 ejecuciones (~15 min)
#   TASA_BAJA=40 TASA_ALTA=110 DURACION=2m CAPACIDADES="1 2" (valores por defecto)
```
