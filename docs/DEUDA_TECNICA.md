# Registro de deuda técnica y capacidades no implementadas

Cada capacidad que **no** está implementada se registra aquí, con su riesgo,
quién la atiende y cuándo; no se presenta como operativa. Responsables:
**SA** = Santiago Avila Gomez · **SS** = Santiago Sánchez Moya. Las fechas
son objetivos para pasar del piloto académico a un uso real.

| # | Deuda | Riesgo si no se atiende | Mitigación actual | Responsable | Fecha objetivo |
|---|---|---|---|---|---|
| D1 | **Una sola EC2** (punto único de falla); sin balanceador gestionado ni varias zonas | Medio: unos 30 s sin servicio por reinicio; si se pierde la instancia, hay que redesplegar | Reinicio automático de contenedores; datos en EBS; respaldo probado; despliegue reproducible en minutos | SA | 2027-03-31 |
| D2 | **Respaldo en el mismo volumen** EBS que la base | Alto si se pierde el volumen: se pierden también los respaldos | `ops/respaldo.sh` con restauración verificada; `DESCARGAR=1` copia al equipo del operador | SS | 2027-02-28 |
| D3 | **Sin trazas distribuidas (OpenTelemetry) ni panel** (Grafana) | Bajo con un solo salto Nginx → Django; crece si se añaden servicios | `X-Request-ID` en Nginx y Django, logs JSON, SLI por minuto (`ops/sli.py`) y alerta por systemd | SS | 2027-03-31 |
| D4 | **Alerta solo en el journal** de la EC2 (sin correo ni chat) | Medio: alguien debe revisar `journalctl -t mesalibre-alerta` | El temporizador evalúa cada 5 min; probado con una caída de la base | SS | 2027-02-28 |
| D5 | **TLS autofirmado, sin dominio ni HSTS** | Medio: los usuarios aprenden a aceptar avisos del navegador | Solo se usa en el sandbox; TLS 1.2/1.3 y cookies `Secure` | SA | Al tener dominio (antes del uso real) |
| D6 | **Login web sin límite de intentos**, y sin límite global por IP ni WAF | Medio: fuerza bruta o inundación contra `/accounts/login/` | La API sí limita (20/min, prueba S01); validadores de contraseña; PBKDF2 | SA | 2027-02-28 |
| D7 | **Secretos visibles con `docker inspect`** en la EC2 (sin rol de instancia: el sandbox no permite `iam:PassRole`) | Bajo: hace falta acceso SSH, restringido a la IP del operador | SSM SecureString; entrega por stdin; nada en disco ni en la imagen | SS | Al disponer de un rol de instancia |
| D8 | **CVE de Debian sin corrección publicada** en la imagen base (53 HIGH, 0 CRITICAL) | Bajo/medio: no son explotables desde la API, pero hay que vigilarlas | Trivy en cada build; `apt-get upgrade` las incorpora cuando salgan; pip retirado | SA | Revisión mensual; evaluar imagen *distroless* para 2027-03-31 |
| D9 | **Alternativa B del ADR no medida** (proceso de cancelaciones pendientes) | Bajo: el criterio de reversión no se cumplió (§16) | Comparación analítica en el ADR 0001 §4.3 y medición de A | SS | Solo si cambia la escala |
| D10 | **Historial de Git anterior a la Fase 0b** con el ID de la cuenta del laboratorio e IPs (no son secretos) | Bajo: la cuenta es temporal | Placeholders desde la Fase 0b; Gitleaks sin hallazgos | SA | Antes de publicar el repositorio |
| D11 | **Herramientas distintas de las sugeridas por el curso**: GitHub Actions en lugar de Forgejo, logs en lugar de OpenTelemetry, Docker Compose en lugar de kind | Bajo: se mantiene la capacidad (CI, imagen, SBOM, despliegue reproducible, trazabilidad) | Justificado en el ADR 0001 §12 y en el ADR 0002 | SA, SS | — (decisión, no deuda) |
| D12 | **`ADR_0001_Reasignacion_de_cupos.docx` desactualizado** (borrador 0.1) | Bajo: puede confundir a quien lo abra | El README y el ADR indican que la fuente es el Markdown v1.1 | SS | Antes de la entrega, si se exige en Word |
