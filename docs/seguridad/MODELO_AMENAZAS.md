# Modelo de amenazas (STRIDE) — Fase 5b, RA10

Alcance: la aplicación desplegada en una EC2 del sandbox de AWS Academy
(Nginx → Django/Gunicorn → PostgreSQL, ver [ADR 0001 §9.5](../adr/ADR_0001_reasignacion_de_cupos.md)),
el repositorio y el pipeline de CI/CD. Evidencias de la cadena de suministro en
[ANALISIS.md](ANALISIS.md).

## 1. Activos y fronteras de confianza

| Activo | Por qué importa |
|---|---|
| Reservas, lista de espera y entregas (`Reserva`, `Entrega`, `EventoReserva`) | Un cupo es un almuerzo: alterar el orden o la invariante `entregas + pendientes ≤ cupos` es el daño principal |
| Credenciales de usuarios y tokens de la API | Permiten actuar como un estudiante o como el personal |
| Secretos de despliegue (`SECRET_KEY`, contraseña de PostgreSQL) | Firmar sesiones o leer toda la base |
| Credenciales temporales de AWS y llave SSH | Control de la infraestructura |

```
Internet ──(1)── Nginx :80/:443 ──(2)── web (Gunicorn) ──(3)── PostgreSQL (red interna de Docker, sin puerto publicado)
Operador ──(4)── SSH :22 (solo su IP /32) · AWS API (SSM)      GitHub Actions ──(5)── GHCR
```

Fronteras: (1) cliente no confiable → proxy; (2) proxy → aplicación (cabeceras
`X-Forwarded-*` y `X-Request-ID` las pone Nginx); (3) aplicación → base;
(4) operador → instancia; (5) código → imagen publicada.

## 2. Amenazas, controles y evidencia

Estado: ✅ probada con una prueba automática o un ensayo · 🔷 control verificado
por configuración o escaneo · ⚠️ riesgo residual aceptado.

| # | STRIDE | Amenaza | Control | Evidencia | Estado |
|---|---|---|---|---|---|
| T1 | **S** Suplantación | Fuerza bruta de contraseñas contra `/api/v1/auth/token/` | Límite de 20 intentos/min por IP (`ScopedRateThrottle`, `DRF_THROTTLE_AUTH`); validadores de contraseña de Django | **S01**: 20 × 400 y el intento 21 → 429, incluso con la contraseña correcta | ✅ |
| T2 | **S** Suplantación | Acceso a la API sin credenciales o con token inválido | `IsAuthenticated` global; token antes que sesión | **A02** (401 con formato uniforme) | ✅ |
| T3 | **T** Manipulación | Petición forjada (CSRF) desde otro sitio con la sesión del estudiante | `CsrfViewMiddleware`; `CSRF_TRUSTED_ORIGINS` solo la URL propia; cookies `Secure` en HTTPS | **S02**: POST sin token CSRF → 403 y ninguna reserva creada | ✅ |
| T4 | **T** Manipulación | Inyección SQL en filtros, rutas o credenciales | Solo ORM (consultas parametrizadas); filtros validados contra una lista (`EstadoTurno.values`); ids `\d+` | **S03**; `grep` sin `.raw(`/`extra(`/`RawSQL` (única SQL literal: `SELECT 1` en `/readyz`); Bandit sin hallazgos (B608) | ✅ |
| T5 | **T** Manipulación | Doble asignación de un cupo por condiciones de carrera | `SELECT … FOR UPDATE` del turno; índice único parcial; `Entrega` 1:1 | **I03–I07** (hilos concurrentes); invariante en el historial en la Fase 5a (30 ≤ 30 en 16 turnos) | ✅ |
| T6 | **T** Manipulación | Inyección de líneas falsas en los logs vía `X-Request-ID` | El id solo se acepta si cumple `[A-Za-z0-9-]{8,64}`; si no, se genera uno nuevo; logs JSON (los saltos de línea se escapan) | **O02** | ✅ |
| T7 | **R** Repudio | "Yo no cancelé" / "no me entregaron" | Bitácora `EventoReserva` de solo inserción, con actor y hora; log de dominio y de acceso con `request_id` y `usuario_id` | **O03**, **O04**, A07 (historial) | ✅ |
| T8 | **I** Divulgación | Ver o cancelar la reserva de otro estudiante (IDOR) | Las consultas filtran por el titular; una reserva ajena responde 404 (no revela que existe) | **A06** (API), **W03** (web) | ✅ |
| T9 | **I** Divulgación | Trazas o datos internos en errores 500 | `DEBUG=False` en producción; 500 genérico; 503 sin detalle si cae la base | **S04**, **O06** | ✅ |
| T10 | **I** Divulgación | Contraseñas o tokens en los logs | El log de acceso registra método, ruta, estado y usuario, nunca el cuerpo ni la cabecera `Authorization` | **O03** (busca la contraseña y el token en las líneas: no están) | ✅ |
| T11 | **I** Divulgación | Secretos en el repositorio o en la imagen | `.env` ignorado; secretos en SSM SecureString, entregados por SSH stdin; `.dockerignore` | Gitleaks sobre **todo** el historial (CI y local: 0 hallazgos); Trivy de la imagen; `verificar.sh` (sin `.env` en disco) | 🔷 |
| T12 | **I** Divulgación | Tráfico en claro (sesión, token) | HTTP → 301 a HTTPS (salvo `/healthz`); TLS 1.2/1.3; cookies `Secure` y `HttpOnly` | `EVIDENCIA_DESPLIEGUE.md` (Fase 4) | 🔷 |
| T13 | **I** Divulgación | Clickjacking y *MIME sniffing* | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin` | **S05**; cabeceras en la evidencia de despliegue | ✅ |
| T14 | **D** Denegación | Inundación de peticiones que satura la única EC2 | Modelo abierto medido: la saturación degrada la latencia sin errores (Fase 5a); límite en el token; `client_max_body_size 1m`; `proxy_read_timeout 30s` | Fase 5a: a 110 op/s, 0 % de errores | ⚠️ sin WAF ni límite global por IP (ver §3) |
| T15 | **D** Denegación | Caída de la base o de una réplica | Sondas separadas (`/healthz` vs `/readyz`); 503 + `Retry-After`; `restart: unless-stopped`; `CONN_HEALTH_CHECKS` | Experimentos de [fallo controlado](../operacion/README.md#4-fallo-controlado-y-recuperación) | ✅ |
| T16 | **E** Elevación | Un estudiante usa operaciones del personal o del administrador | Permisos por grupo (`permisos.py`); vistas web por rol | **A03** (matriz de roles), **W04** | ✅ |
| T17 | **E** Elevación | Redirección abierta tras el retiro (`HTTP_REFERER` externo) | Solo se redirige a URLs del mismo sitio (`url_has_allowed_host_and_scheme`) | **W08** | ✅ |
| T18 | **E** Elevación | Escape desde el contenedor | Imagen sin root (uid 10001); PostgreSQL sin puerto publicado; IMDSv2 obligatorio | `verificar.sh` (uid, IMDSv2) | 🔷 |
| T19 | **E** Elevación | Dependencia o imagen base con vulnerabilidad conocida | `pip-audit` y Trivy en cada PR; SBOM CycloneDX | [ANALISIS.md](ANALISIS.md) | 🔷 |
| T20 | **S/E** | Acceso SSH a la instancia | Puerto 22 solo desde la IP del operador (/32); llave por sesión; sin contraseña | SG en la evidencia de despliegue | 🔷 |

## 3. Riesgos residuales (aceptados y por qué)

| Riesgo | Motivo | Mitigación futura |
|---|---|---|
| Certificado autofirmado y sin HSTS | El sandbox no tiene dominio y la IP cambia en cada sesión | Dominio + Let's Encrypt (o ALB con ACM) y HSTS |
| Sin límite de tasa global por IP ni WAF | Una sola EC2 de laboratorio; AWS WAF no está en el sandbox | `limit_req` en Nginx o AWS WAF/ALB |
| Los secretos se ven con `docker inspect` dentro de la EC2 | Sin `iam:PassRole` la instancia no tiene rol para leer SSM ella misma | Rol de instancia + lectura desde SSM al arrancar |
| El login web (`/accounts/login/`) no tiene límite de intentos | Solo lo usa el personal en el piloto; la API sí lo tiene | `django-axes` o `limit_req` sobre esa ruta |
| El historial de Git anterior a la Fase 0b contiene el ID de la cuenta del laboratorio e IPs | No son secretos (Gitleaks no los marca) y la cuenta es temporal | Reescribir el historial antes de hacer público el repositorio, si se decide |
