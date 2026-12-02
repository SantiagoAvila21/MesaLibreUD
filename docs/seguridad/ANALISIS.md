# Análisis de seguridad: código, dependencias, imagen y secretos (Fase 5b, RA10)

Ejecutado el 2 de diciembre de 2026 sobre la versión `c5157f9`
(rama `ops/observabilidad-seguridad`). Las mismas herramientas corren en cada PR
([`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)). Amenazas y
controles: [MODELO_AMENAZAS.md](MODELO_AMENAZAS.md).

| Control | Herramienta | Alcance | Resultado | En CI |
|---|---|---|---|---|
| Secretos en el repositorio | **Gitleaks 8.30.1** | Todo el historial de Git (45 commits, unos 677 KB) | **0 hallazgos** | Sí, falla si encuentra algo |
| Análisis estático de seguridad | **Bandit** (`-ll`) | `reservas`, `mesalibre`, `ops` (1 905 líneas, sin pruebas ni migraciones) | **0 hallazgos** de severidad media o alta. B310 (`urlopen`) en `ops/sonda.py` anotado con `nosec`: la URL la fija el operador | Sí |
| Reglas de seguridad del linter | **Ruff** (reglas `S`, más `B`, `E`, `F`, `I` y `UP`) | Todo el repositorio | Sin hallazgos | Sí |
| Vulnerabilidades en dependencias Python | **pip-audit** | `requirements.txt` (Django 5.2, DRF 3.18, drf-spectacular 0.30, psycopg 3.3, gunicorn 27) | **Ninguna vulnerabilidad conocida** | Sí |
| Vulnerabilidades en la imagen | **Trivy** (con corrección disponible) | Imagen `python:3.12-slim` (Debian 13.8) con la aplicación | Antes: **1 HIGH** de Debian (`libzstd1`, CVE-2026-124851) y **6 MEDIUM/LOW en el `pip` 25.0.1** de la imagen base (pip-audit no los ve: solo revisa `requirements.txt`). Corregido en el `Dockerfile`: `apt-get upgrade` y **desinstalar pip** de la imagen final (no se usa en ejecución; actualizarlo solo cambiaba esas CVE por las del setuptools que trae incluido). Después: **0 vulnerabilidades con corrección disponible** | Sí: informa HIGH y falla con CRITICAL |
| Inventario de componentes | **SBOM CycloneDX** (Trivy) | Imagen completa | [sbom-imagen.cdx.json](sbom-imagen.cdx.json): 105 componentes (104 bibliotecas y el sistema operativo) | Sí, artefacto de cada build |
| Consultas parametrizadas | `grep` de `.raw(`, `RawSQL`, `.extra(` y `cursor()` | Código de la aplicación | Única SQL literal: `SELECT 1` en `/readyz`, sin datos del usuario. El resto usa el ORM | Prueba S03 |

## Vulnerabilidades sin corrección publicada

Trivy, sin `--ignore-unfixed`, lista además CVE de Debian que **no tienen
versión corregida** (estado *affected* o *fix_deferred*):

- 53 HIGH;
- 83 MEDIUM;
- 84 LOW.

**Ninguna es CRITICAL.** Todas están en paquetes del sistema base Debian, no
en las dependencias Python de la aplicación (pip-audit: 0).

**Decisión:** se aceptan y se revisan en cada build. Cuando Debian publique la
corrección, el `apt-get upgrade` del `Dockerfile` la incorpora en el siguiente
build. Alternativa futura: una imagen *distroless* o *chainguard*, para reducir
la superficie.

## Cómo reproducirlo

```bash
gitleaks git . --redact                                   # o: docker run ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo
bandit -r reservas mesalibre ops -x reservas/tests,reservas/migrations -ll
ruff check .
pip-audit -r requirements.txt
docker build -t mesalibre-web:local .
trivy image --severity HIGH,CRITICAL --ignore-unfixed mesalibre-web:local
trivy image --format cyclonedx --output sbom.cdx.json mesalibre-web:local
python manage.py test reservas.tests.test_seguridad reservas.tests.test_observabilidad -v 2
```
