"""Runner de pruebas que, opcionalmente, genera el informe de ejecución versionable.

Uso:
    python manage.py test reservas --informe docs/pruebas/reportes

Por cada caso registra: ID, nombre, tipo, requisito, entrada, resultado
esperado (tomados del docstring), resultado obtenido (valores que la prueba
registra con ``self.obtenido(...)``), estado y duración. El informe incluye el
hash de Git evaluado, si el árbol estaba limpio y las versiones del entorno.

Formato esperado del docstring de cada prueba::

    U01 · Confirma la reserva cuando hay cupo libre.

    Requisito: R01
    Entrada: turno de 2 cupos vacío; Ana solicita.
    Esperado: Ana CONFIRMADA; eventos SOLICITADA, CONFIRMADA.
"""
import json
import logging
import platform
import re
import subprocess
import time
import unittest
from pathlib import Path

import django
from django.conf import settings
from django.db import connection
from django.test.runner import DiscoverRunner
from django.utils import timezone

TIPOS = {
    "U": "Unitaria (regla de dominio)",
    "I": "Integración",
    "A": "API funcional",
    "C": "Contrato (OpenAPI)",
    "W": "Web (vistas HTML)",
    "O": "Observabilidad",
    "S": "Seguridad",
    "M": "Arquitectura (modularidad)",
}
_CAMPOS = ("Requisito", "Entrada", "Esperado")


def _parsear_docstring(doc):
    doc = (doc or "").strip()
    if not doc:
        return {"id": "", "titulo": "", **{c.lower(): "" for c in _CAMPOS}}
    lineas = [linea.strip() for linea in doc.splitlines()]
    titulo = lineas[0]
    m = re.match(r"^([A-Z]\d{2,3})\s*[·\-:]\s*(.*)$", titulo)
    caso_id, titulo = (m.group(1), m.group(2)) if m else ("", titulo)
    campos = {c.lower(): "" for c in _CAMPOS}
    actual = None
    for linea in lineas[1:]:
        cm = re.match(rf"^({'|'.join(_CAMPOS)}):\s*(.*)$", linea)
        if cm:
            actual = cm.group(1).lower()
            campos[actual] = cm.group(2)
        elif actual and linea:
            campos[actual] += " " + linea
    return {"id": caso_id, "titulo": titulo, **campos}


class ResultadoConEvidencia(unittest.TextTestResult):
    """Acumula, por cada caso, la información necesaria para el informe."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.casos = []
        self._inicio = {}

    def startTest(self, test):
        self._inicio[test.id()] = time.perf_counter()
        super().startTest(test)

    def _registrar(self, test, estado, detalle=""):
        info = _parsear_docstring(getattr(test, "_testMethodDoc", None))
        inicio = self._inicio.pop(test.id(), time.perf_counter())
        self.casos.append(
            {
                **info,
                "prueba": test.id().removeprefix("reservas.tests."),
                "tipo": TIPOS.get(info["id"][:1], "Otra"),
                "estado": estado,
                "duracion_ms": round((time.perf_counter() - inicio) * 1000, 1),
                "obtenido": getattr(test, "_obtenido", {}),
                "detalle": detalle,
            }
        )

    def addSuccess(self, test):
        super().addSuccess(test)
        self._registrar(test, "OK")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._registrar(test, "FALLO", str(err[1])[:500])

    def addError(self, test, err):
        super().addError(test, err)
        self._registrar(test, "ERROR", f"{err[0].__name__}: {str(err[1])[:500]}")

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._registrar(test, "OMITIDA", reason)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            # El fallo de un sub-caso se refleja en el caso padre.
            test._obtenido = {**getattr(test, "_obtenido", {}), f"fallo {subtest._subDescription()}": str(err[1])[:300]}


def _git(*args):
    try:
        return subprocess.run(
            ["git", *args], capture_output=True, text=True, check=True, cwd=settings.BASE_DIR
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


class RunnerConInforme(DiscoverRunner):
    def __init__(self, informe=None, **kwargs):
        super().__init__(**kwargs)
        self.informe = informe

    @classmethod
    def add_arguments(cls, parser):
        super().add_arguments(parser)
        parser.add_argument(
            "--informe",
            metavar="DIR",
            help="Genera INFORME_PRUEBAS.md e informe_pruebas.json en DIR.",
        )

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        # Una línea de acceso por petición ensuciaría la salida de la suite; las
        # pruebas que la verifican usan assertLogs, que reactiva el logger.
        for nombre in ("mesalibre.peticiones", "reservas.dominio"):
            logging.getLogger(nombre).setLevel(logging.CRITICAL)

    def get_resultclass(self):
        return ResultadoConEvidencia if self.informe else super().get_resultclass()

    def run_suite(self, suite, **kwargs):
        resultado = super().run_suite(suite, **kwargs)
        if self.informe and isinstance(resultado, ResultadoConEvidencia):
            self._escribir_informe(resultado)
        return resultado

    # ------------------------------------------------------------------
    def _entorno(self):
        try:
            with connection.cursor() as cur:
                cur.execute("SHOW server_version")
                pg = cur.fetchone()[0]
        except Exception:  # noqa: BLE001
            pg = "desconocida"
        sucio = [
            linea for linea in _git("status", "--porcelain").splitlines() if "docs/pruebas/" not in linea
        ]
        return {
            "commit": _git("rev-parse", "HEAD"),
            "commit_corto": _git("rev-parse", "--short", "HEAD"),
            "rama": _git("rev-parse", "--abbrev-ref", "HEAD"),
            "arbol_limpio": not sucio,
            "fecha": timezone.localtime().isoformat(timespec="seconds"),
            "python": platform.python_version(),
            "django": django.get_version(),
            "postgresql": pg,
            "so": f"{platform.system()} {platform.release()}",
        }

    def _escribir_informe(self, res):
        destino = Path(self.informe)
        destino.mkdir(parents=True, exist_ok=True)
        entorno = self._entorno()
        casos = sorted(res.casos, key=lambda c: (c["id"] or "Z", c["prueba"]))
        totales = {
            "total": len(casos),
            "ok": sum(c["estado"] == "OK" for c in casos),
            "fallos": sum(c["estado"] == "FALLO" for c in casos),
            "errores": sum(c["estado"] == "ERROR" for c in casos),
            "omitidas": sum(c["estado"] == "OMITIDA" for c in casos),
        }
        (destino / "informe_pruebas.json").write_text(
            json.dumps({"entorno": entorno, "totales": totales, "casos": casos}, ensure_ascii=False, indent=2, default=str)
            + "\n",
            encoding="utf-8",
        )

        def celda(texto):
            return str(texto).replace("|", "\\|").replace("\n", " ")

        def obtenido(c):
            if c["estado"] != "OK":
                return f"**{c['estado']}**: {celda(c['detalle'])}"
            if not c["obtenido"]:
                return "Igual al esperado"
            return "; ".join(
                f"{k}={celda(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str))}"
                for k, v in c["obtenido"].items()
            )

        md = [
            "# Informe de ejecución de pruebas",
            "",
            "> Generado automáticamente con "
            "`python manage.py test reservas --informe docs/pruebas/reportes`. No editar a mano.",
            "",
            "| Campo | Valor |",
            "|---|---|",
            f"| Versión evaluada (commit) | `{entorno['commit']}` |",
            f"| Rama | `{entorno['rama']}` |",
            f"| Árbol de trabajo limpio | {'sí' if entorno['arbol_limpio'] else '**no** (había cambios sin commit)'} |",
            f"| Fecha | {entorno['fecha']} |",
            f"| Entorno | Python {entorno['python']} · Django {entorno['django']} · PostgreSQL {entorno['postgresql']} · {entorno['so']} |",
            f"| Resultado | **{totales['ok']}/{totales['total']} OK** · fallos {totales['fallos']} · errores {totales['errores']} · omitidas {totales['omitidas']} |",
            "",
        ]
        for prefijo, nombre in TIPOS.items():
            grupo = [c for c in casos if c["id"].startswith(prefijo)]
            if not grupo:
                continue
            ok = sum(c["estado"] == "OK" for c in grupo)
            md += [
                f"## {nombre} — {ok}/{len(grupo)} OK",
                "",
                "| ID | Caso | Requisito | Entrada | Esperado | Obtenido | Estado | ms |",
                "|---|---|---|---|---|---|---|---|",
            ]
            for c in grupo:
                md.append(
                    f"| {c['id']} | {celda(c['titulo'])}<br>`{c['prueba'].split('.')[-1]}` | {celda(c['requisito'])} "
                    f"| {celda(c['entrada'])} | {celda(c['esperado'])} | {obtenido(c)} "
                    f"| {'✅' if c['estado'] == 'OK' else '❌'} {c['estado']} | {c['duracion_ms']} |"
                )
            md.append("")
        sin_id = [c for c in casos if not c["id"]]
        if sin_id:
            md += ["## Pruebas sin ID", ""] + [f"- `{c['prueba']}`: {c['estado']}" for c in sin_id] + [""]
        (destino / "INFORME_PRUEBAS.md").write_text("\n".join(md), encoding="utf-8")
        self.log(f"\nInforme escrito en {destino.resolve()}")
