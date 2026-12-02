# Registros de decisiones de arquitectura (ADR)

| ADR | Título | Estado |
|---|---|---|
| [0001](ADR_0001_reasignacion_de_cupos.md) | Reasignación de cupos en la lista de espera (alternativa A: misma transacción) | Aceptado v1.1 |
| [0002](ADR_0002_api_rest_drf_openapi.md) | API REST con Django REST Framework y contrato OpenAPI | Aceptado |

- La fuente de verdad son los archivos Markdown. El archivo
  `ADR_0001_Reasignacion_de_cupos.docx`, en la raíz del repositorio, es el
  **borrador 0.1** histórico.
- Los diagramas están escritos en Mermaid dentro de cada ADR (GitHub los
  muestra directamente). Para regenerar los PNG de `img/`:

  ```bash
  bash docs/adr/render_diagramas.sh
  ```
  El script usa `npx @mermaid-js/mermaid-cli`, por lo que requiere Node.js.
