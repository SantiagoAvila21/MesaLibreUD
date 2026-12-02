# Operación y observabilidad (Fases 5b y 6, RA8)

Ensayo del 2 de diciembre de 2026 en el sandbox de AWS Academy: EC2 `t3.small`,
2 réplicas de `web`, versión `c5157f9`. Datos crudos en [datos/](datos/).
Seguridad: [../seguridad/MODELO_AMENAZAS.md](../seguridad/MODELO_AMENAZAS.md).

## 1. SLI y SLO

| SLI | Cómo se mide | SLO |
|---|---|---|
| **Disponibilidad** | % de peticiones (API y páginas, sin sondas ni estáticos) que no responden 5xx, según el log de Nginx | **≥ 99,5 %** mensual (≈ 3,6 h de presupuesto de error) |
| **Latencia** | % de esas peticiones atendidas en < 300 ms (`rt=` de Nginx), **sin contar la emisión de credenciales** (`/api/v1/auth/token/`, `/accounts/login/`) | **≥ 95 %** |
| **Vida** (`/healthz`) | El proceso web responde; no toca la base | Sonda externa cada 1 s |
| **Disponibilidad de datos** (`/readyz`) | PostgreSQL responde (`SELECT 1`) | Sonda externa cada 1 s |
| **Corrección** | Invariante `entregas + pendientes ≤ cupos`, también en el historial | 0 violaciones (`manage.py verificar_invariante`) |

El umbral de 300 ms es el mismo del ensayo de escalamiento (Fase 5a): ahí se
cumplió con holgura a 40 op/s (p95 42 ms).

**Por qué se excluye la emisión de credenciales del SLI de latencia:** el hash
PBKDF2 de Django tarda unos 0,55–0,79 s en la t3.small, y es lento **a
propósito** para frenar la fuerza bruta. Al revisar el log de la Fase 6, las
únicas peticiones por encima de 300 ms eran esas. Esas rutas sí cuentan para
la disponibilidad. Los SLI de los experimentos de la Fase 5b (§4) se
calcularon antes de este ajuste, así que son conservadores.

**Alerta** ([evidencia](datos/alerta.txt)): `ops/instalar_alerta.sh` instala
en la EC2 un temporizador de systemd (Amazon Linux 2023 no trae cron). Cada
5 minutos ejecuta `ops/sli.py --alertar` sobre los últimos 5 minutos del log
de Nginx; si se incumple un SLO, con al menos 20 peticiones, escribe
`ALERTA SLO ...` en el journal.

Prueba del 2 de diciembre:
- con tráfico normal, no alertó;
- con PostgreSQL detenido 40 s y tráfico, alertó:
  `ALERTA SLO (97 peticiones): disponibilidad 58.763 % < 99.5 %`.

```bash
ssh ec2-user@<IP_PUBLICA_EC2> 'sudo bash /opt/mesalibre/current/ops/instalar_alerta.sh'
ssh ec2-user@<IP_PUBLICA_EC2> 'journalctl -t mesalibre-alerta --since today'
```

**Cómo se calcula:** `ops/sli.py` lee el log de acceso de Nginx. Son métricas
derivadas de logs, porque el sandbox no ofrece Prometheus ni CloudWatch Logs
sin rol de instancia:

```bash
ssh -i <llave> ec2-user@<IP_PUBLICA_EC2> "docker logs --since 1h mesalibre-nginx-1 2>/dev/null" | python ops/sli.py --por-minuto
```

Salida: peticiones, errores 5xx, disponibilidad, % bajo 300 ms, p95/p99,
presupuesto de error consumido, códigos y reparto por réplica.

## 2. Logs estructurados y correlación

- **Nginx** genera un `X-Request-ID` por petición, lo envía a Django, lo
  devuelve al cliente y lo escribe en su log junto con la réplica que atendió
  (`upstream=`) y los tiempos (`rt=`, `urt=`).
- **Django** (`mesalibre/observabilidad.py`) acepta ese id solo si es seguro
  (`[A-Za-z0-9-]{8,64}`; si no, genera uno nuevo y así evita la inyección en los
  logs) y escribe **una línea JSON por petición** (`mesalibre.peticiones`):
  método, ruta, estado, duración y usuario. Nunca registra cuerpos ni la
  cabecera `Authorization` (prueba O03).
- **Eventos de dominio** (`reservas.dominio`): `CANCELADA`, `CUPO_REASIGNADO`,
  `ENTREGADA`… con `reserva_id`, `turno_id` y la reserva relacionada. Se emiten
  **solo cuando la transacción se confirma** (prueba O04), así el log nunca
  muestra un cambio que se deshizo.
- Formato: `DJANGO_LOG_FORMAT=json` en producción y `texto` en desarrollo.

Ejemplo real (la misma petición en los dos logs):

```
nginx: <IP> [02/Dec/2026:21:25:40 +0000] "GET /api/v1/turnos/ HTTP/1.1" 401 92 rt=0.004 urt=0.004 upstream=172.18.0.3:8000 rid=6504d3de0259477981a153c6c43d85a5
web:   {"ts": "2026-12-02T21:25:40.584+00:00", "nivel": "WARNING", "logger": "mesalibre.peticiones", "mensaje": "GET /api/v1/turnos/ 401",
        "request_id": "6504d3de0259477981a153c6c43d85a5", "metodo": "GET", "ruta": "/api/v1/turnos/", "estado": 401, "duracion_ms": 2.1, "usuario_id": null}
```

Buscar una petición que un usuario reporta (el id va en la cabecera
`X-Request-ID` de la respuesta):

```bash
for c in $(docker ps -q --filter label=com.docker.compose.service=web); do docker logs $c 2>&1; done | grep <request_id> | jq .
```

## 3. Comportamiento ante fallos (diseño)

| Componente caído | Qué hace el sistema |
|---|---|
| Una réplica de `web` | Nginx reintenta en la otra réplica (`proxy_next_upstream`, que por defecto aplica a errores de conexión); Docker reinicia el contenedor (`restart: unless-stopped`) y el `HEALTHCHECK` marca cuándo vuelve a estar sano |
| PostgreSQL | `/healthz` sigue en 200 (el proceso vive) y `/readyz` responde 503. La API responde **503 `servicio_no_disponible` con `Retry-After: 5`**, sin detalles internos (prueba O06). `CONN_HEALTH_CHECKS` descarta las conexiones rotas al volver la base |
| La EC2 completa | Docker arranca con el sistema y levanta los contenedores. Los datos viven en el volumen EBS `/data/postgres` |

## 4. Fallo controlado y recuperación

`bash ops/fallo_controlado.sh replica|bd|reinicio`.

- Mientras `ops/sonda.py` consulta cada segundo, desde el equipo del operador
  por Internet, `/healthz`, `/readyz` y una lectura autenticada de la API, se
  inyecta el fallo en el segundo ~15.
- Se guardan:
  - la línea de tiempo;
  - el CSV de la sonda;
  - los logs JSON del incidente;
  - el SLI de Nginx minuto a minuto.

| Experimento | Fallo inyectado | Lo que vio el usuario (sonda) | Lo que vio el servidor (Nginx) | Recuperación |
|---|---|---|---|---|
| [**Réplica caída**](datos/replica.linea_de_tiempo.txt) | `kill -9` al proceso principal de `mesalibre-web-1` | `/healthz` y `/readyz` **100 %**. API: 86/87 bien; el único fallo fue un *timeout* de red **antes** del fallo, y esa petición nunca llegó a Nginx | **86 peticiones, 0 errores 5xx.** Justo después del `kill`, 2 respuestas lentas (0,8 s y 2,1 s): Nginx probó la réplica muerta y reintentó en la otra. Reparto 43/43 | Docker reinició la réplica sola: **sana en 19 s**, sin intervención |
| [**Base de datos detenida**](datos/bd.linea_de_tiempo.txt) | `docker stop mesalibre-db-1` durante 30 s | `/healthz` **100 %**; `/readyz` 503 durante 33,6 s; API **503 durante 31,2 s** (ningún 500) | 98 peticiones: 67 × 200 y 31 × 503. Log JSON con la causa y el `request_id` ([logs](datos/bd.logs_web.jsonl)) | **Automática** en ≤ 2 s tras arrancar PostgreSQL, sin reiniciar `web` |
| [**Reinicio de la EC2**](datos/reinicio.linea_de_tiempo.txt) | `sudo systemctl reboot` con datos reales (ficha: 3 reservas, 1 reasignación, 1 entrega) | Sin respuesta durante unos 16 s (la máquina arranca); después **502 durante unos 13 s** (Nginx arriba y `web` aún iniciando). En total, **29,6 s** | 210 peticiones, 6 × 502 durante el arranque | Servicio completo a los 33 s del `reboot`. **Persistencia: huella idéntica** antes y después (`turnos=2 reservas=3 entregas=1 eventos=9`, mismo md5 de la bitácora) |

**Después de los tres fallos:**
- la [ficha completa](datos/ficha_posterior.txt) pasó contra la URL pública
  (`RESULTADO: OK`);
- la [invariante](datos/invariante_posterior.txt) se cumplió en los 3 turnos,
  también en el historial.

**SLI de toda la sesión** ([sli_sesion.json](datos/sli_sesion.json)):
- disponibilidad 92,7 % (47 respuestas 5xx: 31 × 503 y 16 × 502, todas
  durante los fallos inyectados);
- latencia: 97,2 % bajo 300 ms (p95 35 ms).

Es decir, la latencia cumple el SLO, pero los fallos provocados agotan el
presupuesto de error de la sesión. Es lo esperado: muestra que el SLI detecta
los incidentes.

**Hallazgos y decisiones:**
1. **En la EC2, `docker compose` no funciona sin los secretos**, porque el
   archivo de producción los exige (`${VAR:?}`) y, a propósito, no están en
   disco. Para operar se usa `docker` directamente sobre los contenedores
   (`mesalibre-db-1`, `mesalibre-nginx-1`, etc.), como hacen los scripts de `ops/`.
2. **Los 502 tras el reinicio** se deben a que Docker no respeta
   `depends_on: service_healthy` al reiniciar por la política `restart`: Nginx
   arranca antes de que `web` esté sano. Son unos 13 s. Se acepta, porque el
   tiempo total de recuperación (unos 30 s) está muy por debajo del
   presupuesto de error mensual. Una mejora futura sería devolver 503 con
   `Retry-After` desde Nginx (`error_page 502 =503`).
3. La **sonda externa** incluye la red del operador: hubo *timeouts* aislados
   que no llegaron a Nginx. Por eso el SLO se calcula con el log del servidor y
   la sonda sirve para medir la **duración de la interrupción**.

## 5. Respaldo y restauración

`bash ops/respaldo.sh` hace lo siguiente:
1. `pg_dump` (formato custom) a `/data/respaldos/`, en el volumen EBS;
2. restaura en una base temporal;
3. compara la huella;
4. conserva los 7 respaldos más recientes.

Con `DESCARGAR=1` también lo copia al equipo, en `respaldos/`, que está
ignorado por Git.

Resultado ([evidencia](datos/respaldo_restauracion.txt)): respaldo de 52 KB;
original y restaurada con `6 reservas, 18 eventos` y el mismo md5:
**RESTAURACIÓN OK**.

Limitación: el respaldo vive en el mismo volumen. En producción real se
copiaría a S3 con versionado, o se usarían *snapshots* de EBS programados.

## 6. Runbook

| Síntoma / tarea | Qué hacer |
|---|---|
| Desplegar | `bash deploy/aws/desplegar.sh [commit]` (`ESCALA=2` para 2 réplicas). Verifica `/healthz` y `/readyz` desde fuera |
| **Volver a una versión anterior** | `bash deploy/aws/desplegar.sh <commit_anterior>`. La EC2 conserva las 3 últimas versiones en `/opt/mesalibre/releases/` |
| `/readyz` 503 o la API responde 503 | La base no responde: `docker ps -a --filter name=mesalibre-db`, luego `docker logs --tail 50 mesalibre-db-1` y, si está detenida, `docker start mesalibre-db-1`. La aplicación se recupera sola |
| 502 desde Nginx | Ninguna réplica de `web` sana: `docker ps --filter label=com.docker.compose.service=web` y `docker logs <id>`. Si sigue, redesplegar |
| Latencia alta (SLI < 95 % bajo 300 ms) | `docker stats --no-stream`. En la Fase 5a el límite fue la CPU de la t3.small (unas 90 op/s); una segunda réplica no ayuda en la misma máquina |
| Aparece `ALERTA SLO` en `journalctl -t mesalibre-alerta` | Ver qué SLO falló; `docker logs --since 10m mesalibre-nginx-1 2>/dev/null \| python3 /opt/mesalibre/current/ops/sli.py --por-minuto` para ubicar el minuto y seguir las filas de 503/502 de esta tabla |
| Un usuario reporta un error | Pedir el `X-Request-ID` (o la hora) y buscarlo en los logs (§2) |
| ¿Se respetó la regla de cupos? | `docker exec mesalibre-web-1 python manage.py verificar_invariante` |
| Respaldo | `bash ops/respaldo.sh` (antes de cada despliegue con migraciones) |
| Retirar todo | `bash deploy/aws/retirar.sh` (verifica 0 recursos al final) |

## 7. Cómo reproducir

```bash
export AWS_CMD="python -m awscli" AWS_PROFILE=<perfil>      # credenciales del sandbox fuera del repo
bash deploy/aws/aprovisionar.sh
ESCALA=2 bash deploy/aws/desplegar.sh
bash ops/fallo_controlado.sh replica
bash ops/fallo_controlado.sh bd
bash ops/fallo_controlado.sh reinicio
bash ops/respaldo.sh
```

Si la llave `vockey` del laboratorio no coincide con el `.pem` descargado (cada
sandbox genera una nueva), se puede crear una propia y usarla con
`NOMBRE_LLAVE=<nombre> LLAVE_SSH=<ruta.pem>` (ver [DESPLIEGUE_AWS.md](../DESPLIEGUE_AWS.md)).
