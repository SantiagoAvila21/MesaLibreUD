# Cobertura de código de la suite de pruebas

> Generado con `python scripts/generar_reportes_pruebas.py` (coverage.py). No editar a mano.

- Versión evaluada: `6cce4ce738d51a88a1dca0ef0c2d48174b020485`
- Fecha: 2026-12-02T04:04:34-05:00
- Alcance: `reservas/` y `mesalibre/` (sin migraciones ni pruebas).
- Total: **95%**

| Name                                                    |    Stmts |     Miss |   Cover |   Missing |
|-------------------------------------------------------- | -------: | -------: | ------: | --------: |
| mesalibre\\\_\_init\_\_.py                              |        0 |        0 |    100% |           |
| mesalibre\\salud.py                                     |       21 |        3 |     86% |     29-31 |
| mesalibre\\settings.py                                  |       31 |        0 |    100% |           |
| mesalibre\\urls.py                                      |        5 |        0 |    100% |           |
| reservas\\\_\_init\_\_.py                               |        0 |        0 |    100% |           |
| reservas\\admin.py                                      |       35 |        4 |     89% |35, 45, 48, 51 |
| reservas\\api\\\_\_init\_\_.py                          |        0 |        0 |    100% |           |
| reservas\\api\\excepciones.py                           |       25 |        2 |     92% |    45, 49 |
| reservas\\api\\permisos.py                              |       19 |        0 |    100% |           |
| reservas\\api\\serializers.py                           |      110 |        1 |     99% |        87 |
| reservas\\api\\urls.py                                  |        8 |        0 |    100% |           |
| reservas\\api\\views.py                                 |       98 |        0 |    100% |           |
| reservas\\apps.py                                       |        5 |        0 |    100% |           |
| reservas\\management\\\_\_init\_\_.py                   |        0 |        0 |    100% |           |
| reservas\\management\\commands\\\_\_init\_\_.py         |        0 |        0 |    100% |           |
| reservas\\management\\commands\\crear\_datos\_demo.py   |       34 |        4 |     88% |43-44, 51-52 |
| reservas\\management\\commands\\crear\_turnos\_demo.py  |       80 |        1 |     99% |       132 |
| reservas\\management\\commands\\ensayo\_escalamiento.py |       64 |        3 |     95% |     65-67 |
| reservas\\models.py                                     |       99 |        4 |     96% |134, 159, 176, 207 |
| reservas\\services.py                                   |      131 |        5 |     96% |53, 134-135, 156-158 |
| reservas\\urls.py                                       |        3 |        0 |    100% |           |
| reservas\\views.py                                      |       99 |       20 |     80% |50-55, 106-107, 124-125, 133-145, 168-169, 183, 192-193 |
| **TOTAL**                                               |  **867** |   **47** | **95%** |           |
