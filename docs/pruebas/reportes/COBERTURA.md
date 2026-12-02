# Cobertura de código de la suite de pruebas

> Generado con `python scripts/generar_reportes_pruebas.py` (coverage.py). No editar a mano.

- Versión evaluada: `34ca63402cc4f0b191dea3a0830e1e0929359ad9`
- Fecha: 2026-12-02T17:26:55-05:00
- Alcance: `reservas/` y `mesalibre/` (sin migraciones ni pruebas).
- Total: **96%**

| Name                                                     |    Stmts |     Miss |   Cover |   Missing |
|--------------------------------------------------------- | -------: | -------: | ------: | --------: |
| mesalibre\\\_\_init\_\_.py                               |        0 |        0 |    100% |           |
| mesalibre\\observabilidad.py                             |       48 |        2 |     96% |    32, 96 |
| mesalibre\\salud.py                                      |       22 |        0 |    100% |           |
| mesalibre\\settings.py                                   |       43 |        0 |    100% |           |
| mesalibre\\urls.py                                       |        5 |        0 |    100% |           |
| reservas\\\_\_init\_\_.py                                |        0 |        0 |    100% |           |
| reservas\\admin.py                                       |       35 |        0 |    100% |           |
| reservas\\api\\\_\_init\_\_.py                           |        0 |        0 |    100% |           |
| reservas\\api\\excepciones.py                            |       31 |        1 |     97% |        61 |
| reservas\\api\\permisos.py                               |       19 |        0 |    100% |           |
| reservas\\api\\serializers.py                            |      110 |        1 |     99% |        87 |
| reservas\\api\\urls.py                                   |        8 |        0 |    100% |           |
| reservas\\api\\views.py                                  |       98 |        0 |    100% |           |
| reservas\\apps.py                                        |        5 |        0 |    100% |           |
| reservas\\invariante.py                                  |       23 |        0 |    100% |           |
| reservas\\management\\\_\_init\_\_.py                    |        0 |        0 |    100% |           |
| reservas\\management\\commands\\\_\_init\_\_.py          |        0 |        0 |    100% |           |
| reservas\\management\\commands\\crear\_datos\_demo.py    |       34 |        4 |     88% |43-44, 51-52 |
| reservas\\management\\commands\\crear\_turnos\_demo.py   |       80 |        1 |     99% |       132 |
| reservas\\management\\commands\\ensayo\_escalamiento.py  |       63 |        3 |     95% |     64-66 |
| reservas\\management\\commands\\preparar\_carga.py       |       38 |        0 |    100% |           |
| reservas\\management\\commands\\verificar\_invariante.py |       20 |        0 |    100% |           |
| reservas\\models.py                                      |       99 |        4 |     96% |134, 159, 176, 207 |
| reservas\\services.py                                    |      135 |        5 |     96% |57, 147-148, 169-171 |
| reservas\\urls.py                                        |        3 |        0 |    100% |           |
| reservas\\views.py                                       |       99 |       20 |     80% |50-55, 106-107, 124-125, 133-145, 168-169, 183, 192-193 |
| **TOTAL**                                                | **1018** |   **41** | **96%** |           |
