# Atribuciones de componentes de terceros

MesaLibreUD se distribuye bajo la licencia [MIT](../LICENSE). Usa estos
componentes de terceros, cada uno bajo su propia licencia. Las versiones y
licencias de Python salen de los metadatos de los paquetes instalados
(`importlib.metadata`). El inventario completo de la imagen, con 104
bibliotecas y el sistema operativo, está en el
[SBOM CycloneDX](seguridad/sbom-imagen.cdx.json).

## Incluidos en la imagen de la aplicación

| Componente | Versión | Licencia | Uso |
|---|---|---|---|
| Python | 3.12 (imagen `python:3.12-slim`) | PSF-2.0 | Intérprete |
| Debian | 13 (base de la imagen) | Varias, libres (DFSG) | Sistema base del contenedor |
| Django | 5.2 | BSD-3-Clause | Framework web, ORM y migraciones |
| Django REST Framework | 3.18 | BSD-3-Clause | API REST |
| drf-spectacular | 0.30 | BSD-3-Clause | Esquema OpenAPI 3 |
| psycopg / psycopg-binary | 3.3 | LGPL-3.0-only | Conector de PostgreSQL (se usa como biblioteca, sin modificarla) |
| Gunicorn | 27 | MIT | Servidor WSGI |
| asgiref | 3.13 | BSD-3-Clause | Dependencia de Django |
| sqlparse | 0.6 | BSD | Dependencia de Django |
| PyYAML | 6.0 | MIT | Dependencia de drf-spectacular |
| jsonschema, jsonschema-specifications, referencing, rpds-py, attrs | 4.26 · 2025.9 · 0.37 · 2026.9 · 26.1 | MIT | Dependencias de drf-spectacular |
| uritemplate | 4.2 | BSD-3-Clause OR Apache-2.0 | Dependencia de drf-spectacular |
| inflection | 0.5 | MIT | Dependencia de drf-spectacular |
| typing_extensions | 4.16 | PSF-2.0 | Dependencia de varias bibliotecas |

## Servicios en contenedores aparte (no se modifican ni se redistribuyen)

| Componente | Licencia | Uso |
|---|---|---|
| PostgreSQL 16 (`postgres:16-alpine`) | PostgreSQL License | Base de datos |
| Nginx (`nginx:alpine`) | BSD-2-Clause | Proxy inverso, TLS y balanceo |

## Herramientas de desarrollo, CI y medición (no forman parte del producto)

| Herramienta | Licencia | Uso |
|---|---|---|
| k6 (`grafana/k6`) | AGPL-3.0 | Ensayo de carga (Fase 5a), en una EC2 aparte |
| Trivy | Apache-2.0 | Escaneo de la imagen y SBOM |
| Gitleaks | MIT | Búsqueda de secretos en el historial |
| Bandit | Apache-2.0 | Análisis estático de seguridad |
| Ruff | MIT | Linter |
| pip-audit | Apache-2.0 | Vulnerabilidades en dependencias |
| coverage.py | Apache-2.0 | Cobertura de pruebas |
| mermaid-cli | MIT | Render de los diagramas del ADR |
| actionlint | MIT | Validación de los workflows |
| AWS CLI v1 | Apache-2.0 | Aprovisionamiento en AWS Academy |
