# Resumen de la prueba de integración (ficha por HTTP)

> Generado con `python scripts/integracion_ficha.py`. No editar a mano.

- Versión evaluada: `6cce4ce738d51a88a1dca0ef0c2d48174b020485` (rama `test/suite-pruebas-evidencias`)
- Fecha: 2026-12-02T04:05:33-05:00
- Árbol limpio: sí

| Modo | Base de datos | Migraciones | Turno | HTTP | Tablero (E/P/L/Esp/Reasig) | SQL (reasig/entregas/pend/espera/libres/Camila) | Resultado |
|---|---|---|---|---|---|---|---|
| [migrada](migrada/evidencia.md) | `mesalibre` | 2 | #21 | [201, 201, 201, 200, 200, 200, 200] | 1/1/0/0/1 | 1/1/1/0/0/CONFIRMADA | **OK** |
| [limpia](limpia/evidencia.md) | `mesalibre_limpia_20261202040501` | 2 | #2 | [201, 201, 201, 200, 200, 200, 200] | 1/1/0/0/1 | 1/1/1/0/0/CONFIRMADA | **OK** |

**Mismo resultado en ambos modos: sí** · **Veredicto: OK**
