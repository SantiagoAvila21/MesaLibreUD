# ADR 0002 — API REST con Django REST Framework y contrato OpenAPI

| Campo | Valor |
|---|---|
| Estado | **Aceptado** |
| Fecha | 2 de diciembre de 2026 |
| Relacionado con | [ADR 0001](ADR_0001_reasignacion_de_cupos.md), §10 (contrato de la API) |

## Contexto

Hasta el commit `46852eb` el sistema solo tenía vistas HTML con formularios.
Sin embargo, los diagramas del ADR 0001 mostraban una API REST, y el proyecto
exige tres cosas que una API resuelve:

- **Pruebas de contrato** (RA5): hace falta un contrato formal con el que
  comparar las respuestas.
- **Escalamiento** (RA2 y RA8, escenario de rendimiento): el generador de carga (k6) debe ejercitar el sistema
  por HTTP, pasando por Nginx, con respuestas fáciles de comprobar (códigos y
  JSON) y sin manejar CSRF de formularios.
- **Integración:** el caso de la ficha debe ejecutarse "por la API" sobre una
  base inicializada con las migraciones.

## Alternativas

| Opción | Ventajas | Desventajas |
|---|---|---|
| `JsonResponse` de Django a mano | Sin dependencias nuevas | Validación, serialización, permisos y documentación a mano; no hay un esquema OpenAPI fiable |
| **Django REST Framework + drf-spectacular** | Serializadores, permisos por rol, autenticación por sesión y token, OpenAPI 3 generado desde el código, interfaz de documentación | Dos dependencias más (se auditan con `pip-audit` y aparecen en el SBOM) |
| Django Ninja | Tipado con Pydantic, OpenAPI nativo | Menos difundido en el curso; obliga a mezclar dos estilos de vistas |

## Decisión

Se adoptan **Django REST Framework** y **drf-spectacular**:

- La API vive en `/api/v1/` y **reutiliza `reservas/services.py`**. Las vistas
  de la API no contienen reglas de negocio: traducen `ErrorDeDominio` a 422 y
  `Conflicto` a 409.
- Autenticación: `SessionAuthentication` (navegador, con CSRF) y
  `TokenAuthentication` (k6, `curl` y pruebas).
- Permisos por grupo (`Estudiante`, `Personal`, `Administrador`). Las reservas
  ajenas responden 404 para no revelar que existen.
- El esquema se genera con `manage.py spectacular --file docs/api/openapi.yaml`
  y se versiona. CI falla si el esquema generado difiere del versionado
  (detección de cambios de contrato no intencionales).
- Se publica la documentación interactiva en `/api/docs/`.

## Consecuencias

- Las pruebas de contrato validan cada respuesta contra `openapi.yaml`.
- El contrato se convierte en un artefacto revisable en cada PR.
- Hay más superficie de ataque (endpoints JSON). Se mitiga con permisos por
  defecto `IsAuthenticated`, limitación de tasa (*throttling*) en la
  autenticación y pruebas de acceso por rol.
