# Resultados del ensayo de escalamiento

> Generado con `bash carga/ejecutar_ensayo.sh` (tabla: `carga/resumen.py`). Datos crudos en [`datos/`](datos/).

- Fecha: 2026-12-02T05:34-05:00 · commit del código de ensayo: `6e0615a`
- Objetivo (SLO): p95 < 300 ms en lecturas y escrituras, y errores < 1%.
- Recurso variado: réplicas de `web` (1 → 2), 2 workers de Gunicorn cada una; misma EC2 t3.small (2 vCPU) y misma base.

| Capacidad | Carga (op/s objetivo) | op/s logradas | p95 total (ms) | p95 lectura | p95 escritura | Errores | Iter. perdidas | CPU web prom/máx | CPU db prom/máx | Mem web máx | SLO | Invariante (máx historial ≤ cupos) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 réplica(s) web | bajo · 40 | 40.0 | 42 | 42 | 39 | 0.00 % | 0 | 58 % / 139 % | 16 % / 38 % | 128 MiB | ✅ | ✅ 30 ≤ 30 |
| 1 réplica(s) web | alto · 110 | 90.3 | 3189 | 3181 | 3219 | 0.00 % | 2102 | 129 % / 160 % | 35 % / 42 % | 146 MiB | ❌ | ✅ 30 ≤ 30 |
| 2 réplica(s) web | bajo · 40 | 40.0 | 65 | 65 | 69 | 0.00 % | 0 | 62 % / 129 % | 17 % / 38 % | 274 MiB | ✅ | ✅ 30 ≤ 30 |
| 2 réplica(s) web | alto · 110 | 81.7 | 3815 | 3820 | 3791 | 0.00 % | 3137 | 139 % / 161 % | 40 % / 47 % | 287 MiB | ❌ | ✅ 30 ≤ 30 |

CPU en % de un vCPU (la instancia tiene 2: máximo 200 %). Iter. perdidas = operaciones que k6 no pudo lanzar porque no había usuarios virtuales libres (señal de saturación).

## Detalle por ejecución

- **r1-bajo**: 4801 peticiones, mediana 15 ms, p99 185 ms, 409 de negocio 55; reparto Nginx → replica-.2: 4803 (100 %); turnos verificados 8, reasignaciones 179, eventos 2555; muestras de recursos 35.
- **r1-alto**: 11099 peticiones, mediana 2716 ms, p99 3689 ms, 409 de negocio 205; reparto Nginx → replica-.2: 11099 (100 %); turnos verificados 8, reasignaciones 311, eventos 4888; muestras de recursos 30.
- **r2-bajo**: 4801 peticiones, mediana 18 ms, p99 758 ms, 409 de negocio 50; reparto Nginx → replica-.2: 2400 (50 %), replica-.5: 2401 (50 %); turnos verificados 12, reasignaciones 469, eventos 6430; muestras de recursos 22.
- **r2-alto**: 10063 peticiones, mediana 2949 ms, p99 4054 ms, 409 de negocio 183; reparto Nginx → replica-.2: 5033 (50 %), replica-.5: 5032 (50 %); turnos verificados 16, reasignaciones 571, eventos 9400; muestras de recursos 23.

## Comprobación funcional posterior

`scripts/ficha_api.sh` contra la URL pública tras el ensayo: **RESULTADO: OK (turno #33)**
