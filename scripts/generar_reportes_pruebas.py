#!/usr/bin/env python
"""Ejecuta toda la suite con cobertura y regenera los reportes versionados.

Genera en docs/pruebas/reportes/:
- INFORME_PRUEBAS.md / informe_pruebas.json  (caso, requisito, esperado, obtenido, commit)
- COBERTURA.md                                (cobertura de líneas por archivo)

y, salvo ``--sin-integracion``, la evidencia HTTP sobre BD migrada y limpia en
docs/pruebas/evidencias/integracion/.

Uso (raíz del repo, PostgreSQL de desarrollo en marcha, .venv activo):
    python scripts/generar_reportes_pruebas.py

Para que el informe cite un commit exacto, ejecutarlo con el árbol limpio
(todo el código en un commit); los reportes generados se versionan después.
"""
import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
REPORTES = RAIZ / "docs" / "pruebas" / "reportes"


def correr(*cmd, capturar=False):
    print("$", " ".join(cmd))
    return subprocess.run(cmd, cwd=RAIZ, check=False, text=True, capture_output=capturar)


def git(*args):
    r = subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True)
    return r.stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-integracion", action="store_true", help="No ejecutar scripts/integracion_ficha.py")
    args = ap.parse_args()
    py = sys.executable
    REPORTES.mkdir(parents=True, exist_ok=True)

    pruebas = correr(py, "-m", "coverage", "run", "manage.py", "test", "reservas", "--informe", str(REPORTES.relative_to(RAIZ)))
    cobertura = correr(py, "-m", "coverage", "report", "--format=markdown", capturar=True)
    total = next((linea for linea in cobertura.stdout.splitlines() if linea.startswith("| **TOTAL**")), "")
    (REPORTES / "COBERTURA.md").write_text(
        "\n".join(
            [
                "# Cobertura de código de la suite de pruebas",
                "",
                "> Generado con `python scripts/generar_reportes_pruebas.py` (coverage.py). No editar a mano.",
                "",
                f"- Versión evaluada: `{git('rev-parse', 'HEAD')}`",
                f"- Fecha: {datetime.now().astimezone().isoformat(timespec='seconds')}",
                "- Alcance: `reservas/` y `mesalibre/` (sin migraciones ni pruebas).",
                f"- Total: {total.split('|')[4].strip() if total else 'n/d'}",
                "",
                cobertura.stdout,
            ]
        ),
        encoding="utf-8",
    )
    codigo = pruebas.returncode
    if not args.sin_integracion:
        codigo = codigo or correr(py, "scripts/integracion_ficha.py").returncode
    print("\nReportes en", REPORTES, "->", "OK" if codigo == 0 else "CON FALLOS")
    sys.exit(codigo)


if __name__ == "__main__":
    main()
