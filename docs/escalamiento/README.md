# Escalamiento (Fase 5a): conclusiones

- [Metodología](METODOLOGIA.md): objetivo, escenario, niveles, recurso variado y mediciones.
- [Resultados](RESULTADOS.md): tabla generada desde los [datos crudos](datos/).
- Ensayo del 2 de diciembre de 2026, código `6e0615a`. EC2 `t3.small` (2 vCPU) para la aplicación y `t3.micro` aparte como generador de carga.

## Resumen de las 4 ejecuciones

| Capacidad | Carga | op/s logradas | p95 lectura / escritura | Errores | SLO | Invariante (máx historial ≤ cupos) |
|---|---|---|---|---|---|---|
| 1 réplica | 40 op/s | 40,0 | 42 / 39 ms | 0 % | ✅ | ✅ 30 ≤ 30 |
| 1 réplica | 110 op/s | 90,3 | 3 181 / 3 219 ms | 0 % | ❌ | ✅ 30 ≤ 30 |
| 2 réplicas | 40 op/s | 40,0 | 65 / 69 ms | 0 % | ✅ | ✅ 30 ≤ 30 |
| 2 réplicas | 110 op/s | 81,7 | 3 820 / 3 791 ms | 0 % | ❌ | ✅ 30 ≤ 30 |

## Análisis

1. **El objetivo se cumple con la demanda nominal.** A 40 op/s (unas 2 400
   operaciones por minuto, mezcla 80/20), el p95 queda 4 a 7 veces por debajo
   de los 300 ms, sin errores, con cualquiera de las dos capacidades.
2. **La capacidad máxima ronda las 90 op/s con esta instancia.** A 110 op/s el
   sistema no da abasto:
   - la latencia sube a 3–4 s;
   - k6 no puede lanzar entre 2 100 y 3 100 operaciones ("iteraciones perdidas");
   - aun así **no hay ni un error**: la degradación es lenta y controlada,
     sin respuestas 5xx.
3. **La segunda réplica no mejora, empeora un poco** (81,7 frente a 90,3 op/s,
   y p95 de 3,8 s frente a 3,2 s).
   - **Causa:** con 1 réplica, la CPU de web ya promediaba 129 % (pico 160 %) y
     la de PostgreSQL 35 %, cerca del techo de 200 % de los 2 vCPU.
   - **Efecto:** la segunda réplica no añade CPU. Solo agrega procesos que
     compiten por los mismos núcleos (más cambios de contexto y +140 MiB de
     memoria).
   - Es el resultado que el ADR anticipaba (§6.2): *"si la base o la máquina
     son el cuello de botella, agregar réplicas no mejora el rendimiento"*.
   - Escalar requeriría más CPU, ya sea una instancia mayor o separar
     PostgreSQL en otra máquina. Ninguna de las dos opciones está disponible en
     el sandbox, que limita las instancias a `*.medium` (2 vCPU).
4. **El bloqueo por turno no es el limitante.**
   - A carga baja, las escrituras (que toman `SELECT … FOR UPDATE` y reasignan
     en la misma transacción) tienen un p95 igual o menor que el de las
     lecturas (39 frente a 42 ms).
   - En saturación, ambas suben por igual: la espera está en la cola de
     Gunicorn y la CPU, no en el bloqueo de PostgreSQL.
   - Con 4 turnos activos y 571 reasignaciones, la decisión de la alternativa A
     no penalizó la latencia.
   - **No se cumple el criterio de reversión del ADR (§5.2).**
5. **La invariante se cumplió siempre.**
   - Se reconstruyó la ocupación evento a evento en los 16 turnos del ensayo,
     unos 9 400 eventos y 571 reasignaciones.
   - El máximo alcanzado fue exactamente 30 de 30 cupos: los turnos se llenaron
     por completo y **nunca** se superó la capacidad, ni siquiera en saturación
     con 2 réplicas escribiendo a la vez.
6. **Distribución verificada.** Con 2 réplicas, Nginx repartió 50/50:
   2 400/2 401 peticiones en el nivel bajo y 5 033/5 032 en el alto.
7. **Comprobación funcional.** Tras las 4 ejecuciones, la ficha completa pasó
   contra la URL pública: `RESULTADO: OK`.

## Recurso medido y consumo

| Ejecución | CPU web prom/máx | CPU PostgreSQL prom/máx | Memoria web máx |
|---|---|---|---|
| 1 réplica · 40 | 58 % / 139 % | 16 % / 38 % | 128 MiB |
| 1 réplica · 110 | 129 % / 160 % | 35 % / 42 % | 146 MiB |
| 2 réplicas · 40 | 62 % / 129 % | 17 % / 38 % | 274 MiB |
| 2 réplicas · 110 | 139 % / 161 % | 40 % / 47 % | 287 MiB |

La CPU está expresada en % de 1 vCPU; la instancia tiene 2, así que el máximo es 200 %.
